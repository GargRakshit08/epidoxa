"""Deterministic SciPy SLSQP portfolio controller with sector, single-name, cash, and drawdown caps."""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from .calibrator import CalibratedPrediction
from .config import RISK_CAPS
from .ingest import MarketDataset


def _historical_mdd(port_returns: np.ndarray) -> float:
    if len(port_returns) == 0:
        return 0.0
    wealth = np.cumprod(1.0 + port_returns)
    peak = np.maximum.accumulate(wealth)
    dd = (wealth - peak) / np.maximum(peak, 1e-9)
    return float(abs(np.min(dd)))


def optimize_portfolio(
    predictions: list[CalibratedPrediction],
    dataset: MarketDataset,
    caps: dict[str, float] | None = None,
    trailing_drawdown: float = 0.0,
    prev_weights: dict[str, float] | None = None,
) -> dict:
    """Solve constrained Sharpe-maximization over active CALL positions using SLSQP."""
    cfg = dict(RISK_CAPS)
    if caps:
        cfg.update(caps)

    receipts: list[dict] = []
    eligible = [
        p
        for p in predictions
        if p.status == "CALL" and not p.abstention_flag and (p.p_final - p.base_rate) > 0.0
    ]

    if not eligible:
        return {
            "positions": {},
            "cash": 1.0,
            "invested": 0.0,
            "expected_sharpe": 0.0,
            "historical_mdd": 0.0,
            "sector_exposure": {},
            "receipts": [{"rule": "all_declined", "why": "all calls declined or zero positive edge; holding 100% cash"}],
            "weight_diff": {},
            "n_positions": 0,
        }

    codes = [p.company for p in eligible]
    n = len(codes)

    # Build aligned weekly return matrix (T x n)
    pivot = (
        dataset.prices_df[dataset.prices_df["company"].isin(codes)]
        .pivot(index="week_idx", columns="company", values="ret_1w")
        .reindex(columns=codes)
        .fillna(0.0)
    )
    ret_mat = pivot.to_numpy(dtype=float)
    cov = np.cov(ret_mat, rowvar=False) * 52.0 if n > 1 else np.array([[np.var(ret_mat) * 52.0 + 1e-4]])
    cov = cov + np.eye(n) * 1e-4

    # Expected annualized excess return weighted inversely by conformal halfwidth
    mu = np.array(
        [(p.p_final - p.base_rate) * 0.60 / max(0.06, p.conformal_halfwidth * 5.0) for p in eligible],
        dtype=float,
    )

    max_invest = 1.0 - cfg["cash_min"]
    single_cap = cfg["single_max"]
    if trailing_drawdown > cfg["drawdown_break"]:
        single_cap *= 0.5
        max_invest *= 0.5
        receipts.append(
            {
                "rule": "drawdown_breaker",
                "why": f"trailing drawdown {trailing_drawdown:.1%} > {cfg['drawdown_break']:.0%}; halved exposure cap",
            }
        )

    sector_groups: dict[str, list[int]] = {}
    for idx, code in enumerate(codes):
        sec = dataset.meta[code].get("sector", "Other")
        sector_groups.setdefault(sec, []).append(idx)

    def neg_sharpe(w: np.ndarray) -> float:
        port_mu = float(mu @ w)
        port_vol = float(np.sqrt(max(1e-8, w @ cov @ w)))
        return -(port_mu / port_vol) + 0.04 * float(np.sum(w ** 2))

    min_invest = min(max_invest, max(0.25, 0.09 * n))
    if trailing_drawdown > cfg["drawdown_break"]:
        min_invest *= 0.5

    constraints: list[dict] = [
        {"type": "ineq", "fun": lambda w: max_invest - float(np.sum(w))},
        {"type": "ineq", "fun": lambda w: float(np.sum(w)) - min_invest},
    ]
    for idxs in sector_groups.values():
        constraints.append(
            {"type": "ineq", "fun": lambda w, ids=idxs: cfg["sector_max"] - float(np.sum(w[ids]))}
        )

    bounds = [(0.0, single_cap) for _ in range(n)]
    w0 = np.full(n, min(single_cap, max_invest / max(1, n)))

    res = minimize(neg_sharpe, w0, method="SLSQP", bounds=bounds, constraints=constraints, options={"maxiter": 300})
    w_opt = np.clip(res.x if res.success else w0, 0.0, single_cap)

    # Deterministic safety projection in case SLSQP stops near a boundary
    for sec, idxs in sector_groups.items():
        sec_sum = float(np.sum(w_opt[idxs]))
        if sec_sum > cfg["sector_max"]:
            scale = cfg["sector_max"] / sec_sum
            w_opt[idxs] *= scale
            receipts.append(
                {"rule": "sector_max", "sector": sec, "why": f"sector {sec} capped at {cfg['sector_max']:.0%}"}
            )

    tot_w = float(np.sum(w_opt))
    if tot_w > max_invest and tot_w > 0:
        w_opt *= max_invest / tot_w
        receipts.append({"rule": "cash_floor", "why": f"enforced minimum cash floor {1.0 - max_invest:.0%}"})

    # Pathwise drawdown check (2-step convergence for nonlinear compounded returns)
    port_path = ret_mat @ w_opt
    mdd = _historical_mdd(port_path)
    if mdd > cfg["drawdown_break"] and mdd > 0:
        orig_mdd = mdd
        for _ in range(4):
            if mdd <= cfg["drawdown_break"]:
                break
            w_opt *= (cfg["drawdown_break"] * 0.985) / mdd
            port_path = ret_mat @ w_opt
            mdd = _historical_mdd(port_path)
        receipts.append(
            {
                "rule": "mdd_cap",
                "why": f"scaled positions from {orig_mdd:.1%} MDD to {mdd:.1%} (<= {cfg['drawdown_break']:.0%})",
            }
        )

    positions = {
        codes[i]: round(float(w_opt[i]), 4)
        for i in range(n)
        if w_opt[i] >= 0.0025
    }
    positions = dict(sorted(positions.items(), key=lambda kv: -kv[1]))
    invested = round(sum(positions.values()), 4)
    cash = round(max(0.0, 1.0 - invested), 4)

    ann_vol = float(np.sqrt(max(1e-8, w_opt @ cov @ w_opt)))
    ann_ret = float(mu @ w_opt)
    sharpe = round(ann_ret / ann_vol, 3) if ann_vol > 0 else 0.0

    sector_exposure: dict[str, float] = {}
    for code, w in positions.items():
        sec = dataset.meta[code].get("sector", "Other")
        sector_exposure[sec] = round(sector_exposure.get(sec, 0.0) + w, 4)

    weight_diff: dict[str, float] = {}
    if prev_weights is not None:
        all_keys = sorted(set(prev_weights) | set(positions))
        for k in all_keys:
            delta = round(positions.get(k, 0.0) - prev_weights.get(k, 0.0), 4)
            if abs(delta) >= 0.0001:
                weight_diff[k] = delta

    return {
        "positions": positions,
        "cash": cash,
        "invested": invested,
        "expected_sharpe": sharpe,
        "historical_mdd": round(mdd, 4),
        "sector_exposure": dict(sorted(sector_exposure.items(), key=lambda kv: -kv[1])),
        "receipts": receipts,
        "weight_diff": weight_diff,
        "n_positions": len(positions),
    }
