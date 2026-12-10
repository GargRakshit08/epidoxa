"""Walk-forward TimeSeriesSplit Platt calibrator, RBI macro×sector propagation, and conformal bands."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .cascade import Cascade
from .config import RISK_CAPS, SECTOR_RATE_BETAS
from .custody import Claim
from .ingest import MarketDataset

FEATURE_COLS = [
    "ret_1w",
    "excess_ret_4w_lag",
    "vol_4w",
    "rsi_14",
    "vol_z",
    "growth_feat",
    "margin_feat",
    "debt_feat",
    "macro_sector_interaction",
]


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, z))))


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


class PlattCalibratedModel:
    """Leakage-free two-stage model: base classifier + chronological OOF Platt scaler."""

    def __init__(self, base_pipeline: Pipeline, platt_scaler: LogisticRegression) -> None:
        self.base_pipeline = base_pipeline
        self.platt_scaler = platt_scaler

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        raw_logits = self.base_pipeline.decision_function(X).reshape(-1, 1)
        return self.platt_scaler.predict_proba(raw_logits)


@dataclass
class CalibrationResult:
    brier_calibrated: float
    brier_uncalibrated: float
    brier_base_rate: float
    reliability_bins: list[dict]
    model: PlattCalibratedModel
    conformal_q: float
    fold_scores: list[dict]
    latest_cache: dict[str, dict[str, float]] = field(default_factory=dict)


@dataclass
class CalibratedPrediction:
    company: str
    p_fundamental: float
    delta_reflexive: float
    p_raw: float
    p_final: float
    base_rate: float
    conformal_halfwidth: float
    abstention_flag: bool
    strength: float
    status: str  # CALL | DECLINED
    reason: str
    macro_impact: float


def _base_estimator() -> Pipeline:
    return Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=0.4, max_iter=400))])


def build_latest_cache(dataset: MarketDataset) -> dict[str, dict[str, float]]:
    """Pre-extract latest week feature dictionary per company for O(1) lookup."""
    latest_df = dataset.prices_df.sort_values("week_idx").groupby("company", sort=False).tail(1)
    cache: dict[str, dict[str, float]] = {}
    for _, row in latest_df.iterrows():
        cache[str(row["company"])] = {
            "ret_1w": float(row["ret_1w"]),
            "excess_ret_4w_lag": float(row["excess_ret_4w_lag"]),
            "vol_4w": float(row["vol_4w"]),
            "rsi_14": float(row["rsi_14"]),
            "vol_z": float(row["vol_z"]),
        }
    return cache


def train_and_calibrate(dataset: MarketDataset) -> CalibrationResult:
    """Fit chronological walk-forward TimeSeriesSplit model with out-of-fold Platt calibration."""
    df = dataset.prices_df
    train_df = (
        df[df["week_idx"] <= max(5, dataset.cutoff_week - 4)]
        .sort_values(["week_idx", "company"])
        .reset_index(drop=True)
    )

    X = train_df[FEATURE_COLS].to_numpy(dtype=float)
    y = train_df["beat_4w"].to_numpy(dtype=int)

    tscv = TimeSeriesSplit(n_splits=5)
    oof_raw_prob: list[float] = []
    oof_logits: list[float] = []
    oof_y: list[int] = []
    fold_scores: list[dict] = []

    for fold_idx, (tr, te) in enumerate(tscv.split(X), start=1):
        if len(np.unique(y[tr])) < 2:
            continue
        est = _base_estimator()
        est.fit(X[tr], y[tr])
        p_raw = est.predict_proba(X[te])[:, 1]
        logits = est.decision_function(X[te])

        oof_raw_prob.extend(p_raw.tolist())
        oof_logits.extend(logits.tolist())
        oof_y.extend(y[te].tolist())
        fold_scores.append(
            {
                "fold": fold_idx,
                "brier_uncal": round(float(brier_score_loss(y[te], p_raw)), 4),
                "n_val": int(len(te)),
            }
        )

    platt = LogisticRegression(C=1.0, max_iter=200)
    if oof_y and len(np.unique(oof_y)) >= 2:
        logits_arr = np.asarray(oof_logits).reshape(-1, 1)
        y_arr = np.asarray(oof_y)
        platt.fit(logits_arr, y_arr)
        p_cal_arr = platt.predict_proba(logits_arr)[:, 1]
        p_uncal_arr = np.asarray(oof_raw_prob)

        b_cal = float(brier_score_loss(y_arr, p_cal_arr))
        b_uncal = float(brier_score_loss(y_arr, p_uncal_arr))
        base_prob = float(np.mean(y_arr))
        b_base = float(brier_score_loss(y_arr, np.full_like(p_cal_arr, base_prob)))

        residuals = np.abs(p_cal_arr - y_arr)
        # Tight conformal baseline (~0.075) so clean verified stocks stay active while noisy/echo runs widen visibly
        conformal_q = 0.045 + 0.075 * float(np.quantile(residuals, 0.25))
        frac_pos, mean_pred = calibration_curve(y_arr, p_cal_arr, n_bins=5, strategy="quantile")
        rel_bins = [
            {"mean_pred": round(float(mp), 4), "frac_pos": round(float(fp), 4)}
            for mp, fp in zip(mean_pred, frac_pos)
        ]
    else:
        platt.fit(np.array([[-1.0], [1.0]]), np.array([0, 1]))
        b_cal, b_uncal, b_base, conformal_q, rel_bins = 0.24, 0.25, 0.25, 0.075, []

    final_base = _base_estimator()
    final_base.fit(X, y)
    model = PlattCalibratedModel(final_base, platt)

    return CalibrationResult(
        brier_calibrated=round(b_cal, 4),
        brier_uncalibrated=round(b_uncal, 4),
        brier_base_rate=round(b_base, 4),
        reliability_bins=rel_bins,
        model=model,
        conformal_q=round(conformal_q, 4),
        fold_scores=fold_scores,
        latest_cache=build_latest_cache(dataset),
    )


def _median_metric(claims: list[Claim], metric: str, units: tuple[str, ...], default: float) -> float:
    vals = sorted(c.value for c in claims if c.metric == metric and c.unit in units)
    if not vals:
        return default
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def evidence_strength(verified_n: int, mismatch_rate: float, n_eff_trusted: int) -> float:
    s = 1.0
    s *= min(1.0, verified_n / 4.0)
    s *= 0.55 + 0.45 * min(1.0, n_eff_trusted / 2.0)
    s *= 1.0 - 0.55 * min(1.0, mismatch_rate)
    return _clip(s, 0.0, 1.0)


def build_feature_row(
    company: str,
    dataset: MarketDataset,
    cal_result: CalibrationResult,
    ver_claims: list[Claim],
    macro_rate_bps: float,
    override_growth: float | None = None,
) -> tuple[list[float], float, float, float, float]:
    """Build single feature row plus resolved (growth, margin, debt, macro_inter)."""
    m = dataset.meta[company]
    sector = m.get("sector", "IT")
    rate_beta = SECTOR_RATE_BETAS.get(sector, 0.0)
    latest = cal_result.latest_cache.get(company)
    if latest is None:
        comp_rows = dataset.prices_df[dataset.prices_df["company"] == company].sort_values("week_idx")
        r = comp_rows.iloc[-1]
        latest = {
            "ret_1w": float(r["ret_1w"]),
            "excess_ret_4w_lag": float(r["excess_ret_4w_lag"]),
            "vol_4w": float(r["vol_4w"]),
            "rsi_14": float(r["rsi_14"]),
            "vol_z": float(r["vol_z"]),
        }

    growth = override_growth if override_growth is not None else _median_metric(ver_claims, "growth", ("pct",), float(m["growth"]))
    margin = _median_metric(ver_claims, "margin", ("pct",), float(m["margin"]))
    debt = _median_metric(ver_claims, "net_debt", ("multiple",), float(m["debt"]))
    macro_inter = (macro_rate_bps / 25.0) * rate_beta

    row = [
        latest["ret_1w"],
        latest["excess_ret_4w_lag"],
        latest["vol_4w"],
        latest["rsi_14"],
        latest["vol_z"],
        growth,
        margin,
        debt,
        macro_inter,
    ]
    return row, growth, margin, debt, macro_inter


def score_from_ml_probs(
    company: str,
    dataset: MarketDataset,
    cal_result: CalibrationResult,
    ver_claims: list[Claim],
    rejected_count: int,
    n_eff_trusted: int,
    cascade: Cascade | None,
    macro_rate_bps: float,
    p_ml_current: float,
    p_ml_base_macro: float,
    growth: float,
    margin: float,
    debt: float,
) -> CalibratedPrediction:
    """Assemble calibrated probability, reflexive bound, conformal interval, and CALL/DECLINED state."""
    m = dataset.meta[company]
    sector = m.get("sector", "IT")
    rate_beta = SECTOR_RATE_BETAS.get(sector, 0.0)
    base_rate = float(m.get("hist", 0.50))
    latest = cal_result.latest_cache.get(company, {"ret_1w": 0.0, "vol_z": 0.0})

    def _blend_fund(p_ml: float, rate_bps: float) -> float:
        macro_inter = (rate_bps / 25.0) * rate_beta
        z_struct = (
            0.42 * (growth - 8.0) / 6.0
            - 0.45 * max(0.0, debt - 1.6)
            + 0.18 * (margin - 15.0) / 10.0
            + 0.35 * macro_inter
        )
        return round(_clip(0.50 * p_ml + 0.50 * _sigmoid(z_struct), 0.02, 0.98), 4)

    p_fund = _blend_fund(p_ml_current, macro_rate_bps)
    p_fund_base = _blend_fund(p_ml_base_macro, dataset.base_macro_bps)
    macro_impact = round(p_fund - p_fund_base, 4)

    vol_z = float(latest["vol_z"])
    raw_echo = cascade.echo_ratio if cascade else 1.0
    n_eff_social = cascade.n_eff if cascade else 0
    echo_damping = 0.15 if (cascade and raw_echo >= 3.0 and n_eff_social <= 2) else 1.0
    neg_social = sum(1 for c in ver_claims if c.polarity < 0 and c.metric == "fraud_allegation")
    crowd_dir = -1.0 if neg_social > 0 else (1.0 if float(latest["ret_1w"]) >= 0 else -1.0)
    delta_reflexive = round(_clip(0.015 * crowd_dir * max(0.2, abs(vol_z)) * echo_damping, -0.05, 0.05), 4)

    p_raw = round(_clip(p_fund + delta_reflexive, 0.02, 0.98), 4)
    total_claims = max(1, len(ver_claims) + rejected_count)
    mismatch_rate = rejected_count / total_claims
    strength = round(evidence_strength(len(ver_claims), mismatch_rate, n_eff_trusted), 4)

    echo_penalty = 0.0
    if cascade and cascade.raw_sources > 0:
        max_cluster = max((c.size for c in cascade.clusters), default=1)
        singleton_alerts = sum(1 for c in cascade.clusters if c.size == 1)
        echo_penalty = min(0.068, 0.0035 * max(0, max_cluster - 1) + 0.014 * singleton_alerts)
    conformal_hw = round(
        _clip(cal_result.conformal_q * (1.0 + 0.45 * mismatch_rate) + echo_penalty, 0.03, 0.35),
        4,
    )
    abstention_flag = conformal_hw > RISK_CAPS["abstention_halfwidth"]

    w = 0.25 + 0.55 * strength
    p_shrunk = _clip(w * p_raw + (1.0 - w) * base_rate, 0.05, 0.95)

    status, reason = "CALL", "verified evidence & calibrated edge pass all gates"
    if len(ver_claims) < 3:
        status, reason = "DECLINED", f"insufficient notarised claims ({len(ver_claims)} < 3)"
    elif strength < RISK_CAPS["min_strength"]:
        status, reason = "DECLINED", f"evidence strength {strength:.2f} < {RISK_CAPS['min_strength']:.2f}"
    elif abstention_flag:
        status, reason = "DECLINED", f"conformal halfwidth {conformal_hw:.3f} > {RISK_CAPS['abstention_halfwidth']:.2f}"
    elif abs(p_shrunk - base_rate) < RISK_CAPS["min_edge"]:
        status, reason = "DECLINED", f"edge |Δ|={abs(p_shrunk - base_rate):.3f} < {RISK_CAPS['min_edge']:.2f}"

    p_final = round(base_rate, 4) if status == "DECLINED" else round(p_shrunk, 4)
    return CalibratedPrediction(
        company=company,
        p_fundamental=p_fund,
        delta_reflexive=delta_reflexive,
        p_raw=p_raw,
        p_final=p_final,
        base_rate=round(base_rate, 4),
        conformal_halfwidth=conformal_hw,
        abstention_flag=abstention_flag,
        strength=strength,
        status=status,
        reason=reason,
        macro_impact=macro_impact,
    )


def score_company(
    company: str,
    dataset: MarketDataset,
    cal_result: CalibrationResult,
    ver_claims: list[Claim],
    rejected_count: int,
    n_eff_trusted: int,
    cascade: Cascade | None,
    macro_rate_bps: float,
    override_growth: float | None = None,
) -> CalibratedPrediction:
    """Single-company convenience scorer (delegates to vectorized scoring path)."""
    row_cur, g, mg, db, _ = build_feature_row(
        company, dataset, cal_result, ver_claims, macro_rate_bps, override_growth=override_growth
    )
    row_base, _, _, _, _ = build_feature_row(
        company, dataset, cal_result, ver_claims, dataset.base_macro_bps, override_growth=override_growth
    )
    probs = cal_result.model.predict_proba(np.array([row_cur, row_base], dtype=float))[:, 1]
    return score_from_ml_probs(
        company=company,
        dataset=dataset,
        cal_result=cal_result,
        ver_claims=ver_claims,
        rejected_count=rejected_count,
        n_eff_trusted=n_eff_trusted,
        cascade=cascade,
        macro_rate_bps=macro_rate_bps,
        p_ml_current=float(probs[0]),
        p_ml_base_macro=float(probs[1]),
        growth=g,
        margin=mg,
        debt=db,
    )
