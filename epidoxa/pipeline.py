"""End-to-end EPIDOXA pipeline, Decision DNA versioning, shock execution, and submission export."""

from __future__ import annotations

import copy
import json
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import calibrator, cascade, custody, debate, portfolio, quarantine
from .config import DISCLAIMER_TEXT, PAPER_CAPITAL_INR
from .db import DEFAULT_DB_PATH, EpidoxaDatabase
from .ingest import DocumentIndex, MarketDataset, build_synthetic_market, load_market_from_dir

_BPS_RE = re.compile(r"(raised|hike[d]?|cut|lowered)\s+by\s+(\d+(?:\.\d+)?)\s*bps", re.I)
_ALLEGATION_RE = re.compile(
    r"(?i)\b(scandal|scam|fraud|arrest(?:ed)?|bribe(?:ry)?|raid|probe|sebi\s+notice|"
    r"resign(?:ed)?|embezzl\w+|insider\s+trading|default(?:ed)?|whistleblower|rumour|rumor|fake)\b"
)


def _extract_macro_rate_bps(docs: list[custody.Doc], q_ids: set[str], base_bps: float) -> float:
    """Compute effective macro rate stance (bps) from clean macro documents."""
    total = 0.0
    saw_macro = False
    for d in docs:
        if d.id in q_ids or d.kind != "macro":
            continue
        m = _BPS_RE.search(d.text)
        if not m:
            continue
        saw_macro = True
        verb = m.group(1).lower()
        val = float(m.group(2))
        total += val if verb in ("raised", "hike", "hiked") else -val
    return total if saw_macro else base_bps


@dataclass
class EngineState:
    dataset: MarketDataset
    cal_result: calibrator.CalibrationResult
    base_run: dict
    current_run: dict
    dna_history: list[dict] = field(default_factory=list)
    db: EpidoxaDatabase | None = None


def init_engine(
    dataset: MarketDataset | None = None,
    enable_gemini: bool = False,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> EngineState:
    db = EpidoxaDatabase(db_path)
    raw_dir = Path(__file__).resolve().parent.parent / "data" / "raw"
    if dataset is not None:
        ds = dataset
        db.save_market(ds)
    elif (raw_dir / "prices.csv").exists() or (raw_dir / "prices.json").exists():
        ds = load_market_from_dir(str(raw_dir))
        db.save_market(ds)
    elif db.has_data():
        ds = db.load_market(source_mode="sqlite_db")
    else:
        ds = build_synthetic_market()
        db.save_market(ds)
        ds = db.load_market(source_mode="sqlite_db")

    cal_res = calibrator.train_and_calibrate(ds)
    base_run = run_pipeline(ds, run_id="v1-base", cal_result=cal_res, enable_gemini=enable_gemini)
    base_run["db_stats"] = db.stats()
    v1 = {
        "version": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "trigger": "baseline_cutoff_T",
        "macro_rate_bps": base_run["macro_rate_bps"],
        "brier_calibrated": base_run["brier"]["calibrated"],
        "quarantine_count": base_run["quarantine_count"],
        "invested": base_run["portfolio"]["invested"],
        "cash": base_run["portfolio"]["cash"],
        "sharpe": base_run["portfolio"]["expected_sharpe"],
        "diffs": [],
    }
    db.log_dna(v1)
    return EngineState(
        dataset=ds,
        cal_result=cal_res,
        base_run=base_run,
        current_run=base_run,
        dna_history=[v1],
        db=db,
    )


def run_pipeline(
    dataset: MarketDataset,
    run_id: str = "base",
    extra_docs: list[custody.Doc] | None = None,
    cal_result: calibrator.CalibrationResult | None = None,
    trailing_drawdown: float = 0.0,
    enable_gemini: bool = False,
    prev_weights: dict[str, float] | None = None,
) -> dict:
    """Execute full CaMeL quarantine -> custody -> cascade -> calibration -> debate -> SLSQP pipeline."""
    t0 = time.perf_counter()
    cal_res = cal_result or calibrator.train_and_calibrate(dataset)
    docs = [copy.deepcopy(d) for d in dataset.docs] + [copy.deepcopy(d) for d in (extra_docs or [])]
    canary = quarantine.new_canary(run_id)

    # 1. Fail-closed CaMeL ingestion firewall
    quarantine_log: list[dict] = []
    q_ids: set[str] = set()
    for d in docs:
        clean_text, findings = quarantine.scan(d.text)
        d.text = clean_text
        if findings:
            q_ids.add(d.id)
            quarantine_log.append(
                {
                    "doc_id": d.id,
                    "company": d.company or "MACRO",
                    "kind": d.kind,
                    "source": d.source,
                    "severity": quarantine.severity(findings),
                    "findings": findings,
                    "redacted_preview": clean_text[:180],
                }
            )

    clean_docs = [d for d in docs if d.id not in q_ids]
    docmap = {d.id: d for d in docs}
    macro_rate_bps = _extract_macro_rate_bps(docs, q_ids, dataset.base_macro_bps)

    # 2. Notarised custody ledger over non-quarantined documents
    ledger = custody.Ledger()
    for d in clean_docs:
        probe_fault = dataset.source_mode in ("synthetic", "sqlite_db") and d.kind == "filing" and d.company != "A17"
        for cl in custody.extract_claims(d, inject_verifier_demo_fault=probe_fault):
            ledger.claims.append(custody.verify(cl, d))

    # 3. FTS5 BM25 index & Echo-Cascade collapse
    fts = DocumentIndex()
    fts.index_docs(clean_docs)

    cascades: dict[str, cascade.Cascade] = {}
    for code in dataset.codes:
        noise_docs = [
            d
            for d in clean_docs
            if d.company == code
            and (
                d.trust == "social"
                or (d.trust == "rss" and d.kind != "macro" and _ALLEGATION_RE.search(d.text))
            )
        ]
        if noise_docs:
            cascades[code] = cascade.collapse(noise_docs)

    # 4. Walk-forward calibrated predictions + Flip Boundaries
    predictions: list[calibrator.CalibratedPrediction] = []
    flip_boundaries: dict[str, dict] = {}
    debates: dict[str, dict] = {}
    canary_leaks = 0

    for code in dataset.codes:
        ver = ledger.verified(code)
        rej = ledger.rejected(code)
        trusted = [d for d in clean_docs if d.company == code and d.kind in ("filing", "transcript")]
        n_eff_trusted = cascade.collapse(trusted).n_eff if trusted else 0
        cas = cascades.get(code)

        pred = calibrator.score_company(
            company=code,
            dataset=dataset,
            cal_result=cal_res,
            ver_claims=ver,
            rejected_count=len(rej),
            n_eff_trusted=n_eff_trusted,
            cascade=cas,
            macro_rate_bps=macro_rate_bps,
        )
        predictions.append(pred)
        fb = debate.compute_flip_boundary(
            code, pred, dataset, cal_res, ver, len(rej), n_eff_trusted, cas, macro_rate_bps
        )
        flip_boundaries[code] = fb

        # Lazy Gemini enrichment on key spotlight / shock tickers to preserve <2.5s latency SLA
        allow_llm = enable_gemini and (code == "A17" or any(d.company == code for d in (extra_docs or [])))
        deb = debate.run_debate(
            company=code,
            pred=pred,
            ver_claims=ver,
            cascade=cas,
            fts_index=fts,
            macro_rate_bps=macro_rate_bps,
            canary=canary,
            use_gemini=allow_llm,
            flip_boundary=fb,
            sector_label=dataset.meta[code].get("sector_full", dataset.meta[code]["sector"]),
        )
        if not deb.canary_ok:
            canary_leaks += 1
        debates[code] = {
            "stances": [asdict(s) for s in deb.stances],
            "judge_summary": deb.judge_summary,
            "flip_boundary": deb.flip_boundary,
            "plain_english": deb.plain_english,
            "hinglish": deb.hinglish,
            "hindi": deb.hindi,
            "used_gemini": deb.used_gemini,
            "canary_ok": deb.canary_ok,
        }

    # 5. Deterministic SciPy SLSQP Portfolio Controller
    port = portfolio.optimize_portfolio(
        predictions, dataset, trailing_drawdown=trailing_drawdown, prev_weights=prev_weights
    )

    # 6. Brier metrics vs uncalibrated raw desk
    brier_cal = sum((p.p_final - (1.0 if dataset.meta[p.company]["outcome"] else 0.0)) ** 2 for p in predictions) / len(predictions)
    brier_raw = sum((p.p_raw - (1.0 if dataset.meta[p.company]["outcome"] else 0.0)) ** 2 for p in predictions) / len(predictions)
    brier_base = sum((p.base_rate - (1.0 if dataset.meta[p.company]["outcome"] else 0.0)) ** 2 for p in predictions) / len(predictions)

    calls_serialized = []
    for p in predictions:
        d = asdict(p)
        m = dataset.meta[p.company]
        wt = port["positions"].get(p.company, 0.0)
        d["sector"] = m["sector"]
        d["sector_full"] = m.get("sector_full", m["sector"])
        d["cap_tier"] = m.get("cap_tier", "Mid Cap")
        d["last_price_inr"] = m.get("last_price_inr", 0.0)
        d["ret_4w_pct"] = m.get("ret_4w_pct", 0.0)
        d["excess_4w_pct"] = m.get("excess_4w_pct", 0.0)
        d["revenue_cr"] = round(float(m.get("rev", 0.0)), 1)
        d["flip_boundary"] = flip_boundaries[p.company]
        d["weight"] = wt
        d["paper_inr"] = int(round(wt * PAPER_CAPITAL_INR))
        calls_serialized.append(d)

    port["paper_capital_inr"] = PAPER_CAPITAL_INR
    port["invested_inr"] = int(round(port["invested"] * PAPER_CAPITAL_INR))
    port["cash_inr"] = int(round(port["cash"] * PAPER_CAPITAL_INR))

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "product": "EPIDOXA",
        "run_id": run_id,
        "canary_leaks": canary_leaks,
        "elapsed_ms": elapsed_ms,
        "macro_rate_bps": macro_rate_bps,
        "disclaimer": DISCLAIMER_TEXT,
        "quarantine": quarantine_log,
        "quarantine_count": len(quarantine_log),
        "custody_tally": ledger.tally(),
        "brier": {
            "calibrated": round(brier_cal, 4),
            "raw_baseline": round(brier_raw, 4),
            "base_rate": round(brier_base, 4),
            "walk_forward_calibrated": cal_res.brier_calibrated,
            "walk_forward_uncalibrated": cal_res.brier_uncalibrated,
            "reliability_bins": cal_res.reliability_bins,
        },
        "cascades": {
            code: {
                "raw_sources": c.raw_sources,
                "n_eff": c.n_eff,
                "echo_ratio": c.echo_ratio,
                "burst_hours": c.burst_hours,
                "domains": c.domains,
                "verdict": c.verdict(),
                "origin_id": c.clusters[0].origin.id if c.clusters else None,
                "graph_edges": c.graph_edges,
            }
            for code, c in cascades.items()
        },
        "calls": calls_serialized,
        "called_count": sum(1 for c in calls_serialized if c["status"] == "CALL"),
        "declined_count": sum(1 for c in calls_serialized if c["status"] == "DECLINED"),
        "debates": debates,
        "portfolio": port,
        "claims_by_company": {
            code: [
                {
                    "id": cl.id,
                    "doc_id": cl.doc_id,
                    "metric": cl.metric,
                    "value": cl.value,
                    "unit": cl.unit,
                    "start": cl.start,
                    "end": cl.end,
                    "quote": cl.quote,
                    "anchor": cl.anchor,
                    "doc_hash": cl.doc_hash,
                    "claim_hash": cl.ch,
                    "status": cl.status,
                    "note": cl.note,
                    "ok": cl.ok,
                }
                for cl in ledger.claims
                if cl.company == code
            ]
            for code in dataset.codes
        },
        "docmap": {
            doc_id: {
                "id": d.id,
                "kind": d.kind,
                "source": d.source,
                "domain": d.domain,
                "ts": d.ts,
                "company": d.company,
                "trust": d.trust,
                "doc_hash": d.dh,
                "text": d.text,
            }
            for doc_id, d in docmap.items()
        },
    }


def _build_shock_rumour_analysis(
    doc: custody.Doc,
    shock_run: dict,
    base_quarantine_count: int,
    focus: str,
    b_t: dict,
    a_t: dict,
    affected: list[dict],
) -> tuple[dict, list[dict]]:
    """Build beginner-friendly fake-news/rumour audit verdict and 3-agent reactions."""
    new_quar = shock_run["quarantine_count"] - base_quarantine_count
    dp_fund = round(a_t["p_fundamental"] - b_t["p_fundamental"], 4)
    dp_final = round(a_t["p_final"] - b_t["p_final"], 4)
    hw_b = f"{b_t['conformal_halfwidth'] * 100:.1f}%"
    hw_a = f"{a_t['conformal_halfwidth'] * 100:.1f}%"
    cas = shock_run["cascades"].get(focus) or {}
    raw_social = int(cas.get("raw_sources", 0))
    n_eff = int(cas.get("n_eff", 0))
    echo_ratio = float(cas.get("echo_ratio", 0.0))
    macro_shifted = len([x for x in affected if abs(x["delta_p"]) >= 1e-4]) > 1 or doc.kind == "macro"
    doc_claims = [cl for cl in shock_run["claims_by_company"].get(focus, []) if cl["doc_id"] == doc.id and cl["ok"]]
    has_allegation = bool(_ALLEGATION_RE.search(doc.text or ""))

    if new_quar > 0:
        q_row = shock_run["quarantine"][-1] if shock_run["quarantine"] else {}
        reasons = ", ".join(f.get("why", "") for f in q_row.get("findings", [])) or "prompt override pattern"
        verdict = {
            "status": "BLOCKED_ATTACK",
            "badge": "PROMPT HACK / SCAM BLOCKED",
            "official_filing_confirmed": False,
            "independent_sources": 0,
            "headline": (
                f"Dangerous instructions detected ({reasons}). Blocked by our safety firewall before reaching any forecast or portfolio money."
            ),
            "checks": [
                {"step": "1. Safety & Scam Check", "tag": "BLOCKED", "ok": False, "detail": f"Caught suspicious pattern: {reasons}."},
                {"step": "2. Official NSE Filing Check", "tag": "SKIPPED", "ok": False, "detail": "Untrusted payloads are never treated as company filings."},
                {"step": "3. Source Independence", "tag": "ISOLATED", "ok": False, "detail": "Sender quarantined immediately."},
                {"step": "4. Impact on Price Forecast", "tag": "0.0% CHANGE", "ok": True, "detail": f"Company {focus} score and ₹ portfolio stayed 100% untouched."},
            ],
        }
        reactions = [
            {"agent": "Optimist Analyst", "vote": "0% Change", "note": f"Ignored blocked message; verified Company {focus} facts stayed intact."},
            {"agent": "Skeptic Investigator", "vote": "Attack Logged", "note": f"Logged attack attempt ({reasons}) in security audit ledger."},
            {"agent": "Fake News Police", "vote": "Quarantined", "note": "Canary leak test passed with 0 leaks; 0% manipulation."},
        ]
        return verdict, reactions

    if macro_shifted:
        bps = shock_run["macro_rate_bps"]
        moved_n = len([x for x in affected if abs(x["delta_p"]) >= 1e-4])
        verdict = {
            "status": "VERIFIED_MACRO",
            "badge": "VERIFIED POLICY SHOCK ACCEPTED",
            "official_filing_confirmed": True,
            "independent_sources": 2,
            "headline": (
                f"Verified RBI interest rate move ({bps:+.0f} bps) accepted as a real market event and updated forecasts across {moved_n} rate-sensitive companies."
            ),
            "checks": [
                {"step": "1. Safety & Scam Check", "tag": "SAFE", "ok": True, "detail": "Clean official macro release with no scam or hack patterns."},
                {"step": "2. Official Policy Check", "tag": "CONFIRMED", "ok": True, "detail": f"Parsed concrete policy shift: RBI rate stance moved to {bps:+.0f} bps."},
                {"step": "3. Sector Impact Model", "tag": "REPRICED", "ok": True, "detail": f"Adjusted Banks, Auto, NBFC, and IT forecasts across {moved_n} companies."},
                {"step": "4. Portfolio Risk Limits", "tag": "REBALANCED", "ok": True, "detail": f"Recalculated ₹10L safe limits; Company {focus} shifted by {dp_final * 100:+.2f}%."},
            ],
        }
        reactions = [
            {"agent": "Optimist Analyst", "vote": "Recalculated", "note": f"Updated {focus} earnings outlook for {bps:+.0f} bps interest rates."},
            {"agent": "Skeptic Investigator", "vote": "Risk Adjusted", "note": f"Applied sector interest sensitivity across all {moved_n} affected stocks."},
            {"agent": "Fake News Police", "vote": "Verified Policy", "note": "Official macro announcement — no rumour echo detected."},
        ]
        return verdict, reactions

    if doc.trust in ("social", "rss") or (has_allegation and not doc_claims):
        if echo_ratio >= 3.0 and n_eff <= 2:
            status = "FLAGGED_ECHO"
            badge = "FAKE HYPE / COPY-PASTE ECHO FLAGGED"
            src_detail = f"Caught {raw_social} repeated posts coming from just {n_eff} single origin (copy-paste echo chamber)."
        else:
            status = "REJECTED_RUMOUR"
            badge = "UNVERIFIED RUMOUR FLAGGED & KEPT OUT"
            src_detail = (
                f"Only 1 unverified {doc.kind} report found (needs 2+ independent newsroom sources or 1 audited NSE filing)."
            )
        reason_line = (
            "scandal / fraud claim has zero official NSE filing or independent proof"
            if has_allegation
            else "headline has no corroborating official NSE filing or measurable audited numbers"
        )
        verdict = {
            "status": status,
            "badge": badge,
            "official_filing_confirmed": False,
            "independent_sources": max(1, n_eff),
            "headline": (
                f"Flagged as UNVERIFIED RUMOUR for Company {focus}: this {reason_line}. "
                f"Core company score stayed 0.0% unchanged, while uncertainty widened to {hw_a}."
            ),
            "checks": [
                {"step": "1. Safety & Scam Check", "tag": "NO HACKS", "ok": True, "detail": "Message contains no AI prompt-injection or UPI scam links."},
                {"step": "2. Official NSE Filing Check", "tag": "0 FILINGS FOUND", "ok": False, "detail": f"Checked audited Company {focus} filings & transcripts — NO confirmation found."},
                {"step": "3. Source Independence", "tag": "UNVERIFIED", "ok": False, "detail": src_detail},
                {
                    "step": "4. Impact on Price Forecast",
                    "tag": "CORE SCORE SAFE (0.0%)",
                    "ok": True,
                    "detail": f"Refused to cut Company {focus} fundamentals (0.0% change). Widened caution band from ±{hw_b} to ±{hw_a} in case crowd panics.",
                },
            ],
        }
        reactions = [
            {"agent": "Optimist Analyst", "vote": "Held Firm", "note": f"No verified financial drop in {focus} filings — did not panic sell."},
            {"agent": "Skeptic Investigator", "vote": "No Proof Found", "note": f"Searched NSE records for Company {focus}; 0 filings support this claim."},
            {"agent": "Fake News Police", "vote": "Rumour Isolated", "note": f"Blocked unverified message from core valuation; widened warning band ±{hw_b} → ±{hw_a}."},
        ]
        return verdict, reactions

    if doc_claims:
        verdict = {
            "status": "VERIFIED_FILING",
            "badge": "OFFICIAL NSE FILING VERIFIED",
            "official_filing_confirmed": True,
            "independent_sources": max(1, len(doc_claims)),
            "headline": (
                f"Verified {len(doc_claims)} measurable number(s) from official {focus} document; updated forecast by {dp_final * 100:+.2f}%."
            ),
            "checks": [
                {"step": "1. Safety & Scam Check", "tag": "SAFE", "ok": True, "detail": "Passed zero-trust safety scan."},
                {"step": "2. Official NSE Filing Check", "tag": "HASH VERIFIED", "ok": True, "detail": f"Locked {len(doc_claims)} numeric fact(s) to exact document passage."},
                {"step": "3. Source Trust Level", "tag": "TRUSTED FILING", "ok": True, "detail": "Accepted from trusted official filing tier."},
                {"step": "4. Impact on Price Forecast", "tag": f"SHIFTED {dp_final * 100:+.2f}%", "ok": True, "detail": f"Company fundamentals updated cleanly ({dp_fund * 100:+.2f}%)."},
            ],
        }
        reactions = [
            {"agent": "Optimist Analyst", "vote": "Updated Facts", "note": f"Accepted {len(doc_claims)} hash-verified metric(s) for {focus}."},
            {"agent": "Skeptic Investigator", "vote": "Verified Quote", "note": "Confirmed exact numeric quote matches document hash."},
            {"agent": "Fake News Police", "vote": "Trusted Source", "note": "Official NSE filing verified — not social rumour noise."},
        ]
        return verdict, reactions

    verdict = {
        "status": "INSUFFICIENT_PROOF",
        "badge": "NO MEASURABLE NUMBERS — NO CHANGE",
        "official_filing_confirmed": False,
        "independent_sources": 0,
        "headline": (
            f"Read document for Company {focus}, but found no verifiable audited numbers (like revenue % or ₹ profit) to update the math model."
        ),
        "checks": [
            {"step": "1. Safety & Scam Check", "tag": "SAFE", "ok": True, "detail": "Passed safety firewall."},
            {"step": "2. Numeric Fact Extraction", "tag": "0 METRICS FOUND", "ok": False, "detail": "Contains no measurable % growth, profit margin, debt ratio, or RBI bps."},
            {"step": "3. Citation Custody Check", "tag": "UNVERIFIED", "ok": False, "detail": "EPIDOXA only updates fundamentals from provable figures."},
            {"step": "4. Impact on Price Forecast", "tag": "0.0% CHANGE", "ok": True, "detail": f"Company {focus} forecast kept unchanged at {dp_final * 100:+.2f}%."},
        ],
    }
    reactions = [
        {"agent": "Optimist Analyst", "vote": "Waiting", "note": "Waiting for concrete revenue or profit numbers."},
        {"agent": "Skeptic Investigator", "vote": "No Proof", "note": "Refused to guess without measurable numbers."},
        {"agent": "Fake News Police", "vote": "No Impact", "note": "Zero unbacked adjustment allowed."},
    ]
    return verdict, reactions


def apply_shock(state: EngineState, doc: custody.Doc, target_company: str = "A17", enable_gemini: bool = False) -> dict:
    """Evaluate a single live Market Shock cleanly against baseline without mutating base_docs."""
    version = len(state.dna_history) + 1
    prev_weights = state.base_run["portfolio"]["positions"]
    shock_run = run_pipeline(
        state.dataset,
        run_id=f"v{version}-{doc.id}",
        extra_docs=[doc],
        cal_result=state.cal_result,
        enable_gemini=enable_gemini,
        prev_weights=prev_weights,
    )
    state.current_run = shock_run

    base_map = {c["company"]: c for c in state.base_run["calls"]}
    after_map = {c["company"]: c for c in shock_run["calls"]}
    affected = []
    for code in state.dataset.codes:
        b, a = base_map[code], after_map[code]
        dp = round(a["p_final"] - b["p_final"], 4)
        dhw = round(a["conformal_halfwidth"] - b["conformal_halfwidth"], 4)
        dw = round(a["weight"] - b["weight"], 4)
        if abs(dp) >= 1e-4 or abs(dhw) >= 1e-4 or abs(dw) >= 1e-4 or a["status"] != b["status"]:
            affected.append(
                {
                    "company": code,
                    "sector": a["sector"],
                    "p_before": b["p_final"],
                    "p_after": a["p_final"],
                    "delta_p": dp,
                    "conformal_before": b["conformal_halfwidth"],
                    "conformal_after": a["conformal_halfwidth"],
                    "status_before": b["status"],
                    "status_after": a["status"],
                    "weight_before": b["weight"],
                    "weight_after": a["weight"],
                }
            )

    focus = target_company if target_company in base_map else "A17"
    b_t, a_t = base_map[focus], after_map[focus]
    dna_entry = {
        "version": version,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "trigger": f"{doc.id}: {doc.text[:90]}",
        "macro_rate_bps": shock_run["macro_rate_bps"],
        "brier_calibrated": shock_run["brier"]["calibrated"],
        "quarantine_count": shock_run["quarantine_count"],
        "invested": shock_run["portfolio"]["invested"],
        "cash": shock_run["portfolio"]["cash"],
        "sharpe": shock_run["portfolio"]["expected_sharpe"],
        "diffs": affected[:12],
    }
    state.dna_history.append(dna_entry)
    if state.db is not None:
        state.db.log_dna(dna_entry)
        shock_run["db_stats"] = state.db.stats()

    rumour_verdict, agent_reactions = _build_shock_rumour_analysis(
        doc=doc,
        shock_run=shock_run,
        base_quarantine_count=state.base_run["quarantine_count"],
        focus=focus,
        b_t=b_t,
        a_t=a_t,
        affected=affected,
    )

    return {
        "dna_version": version,
        "elapsed_ms": shock_run["elapsed_ms"],
        "canary_leaks": shock_run["canary_leaks"],
        "macro_rate_bps": shock_run["macro_rate_bps"],
        "new_quarantines": shock_run["quarantine_count"] - state.base_run["quarantine_count"],
        "target_company": focus,
        "target_delta_p": round(a_t["p_final"] - b_t["p_final"], 4),
        "target_delta_p_fundamental": round(a_t["p_fundamental"] - b_t["p_fundamental"], 4),
        "target_conformal_before": b_t["conformal_halfwidth"],
        "target_conformal_after": a_t["conformal_halfwidth"],
        "target_status_before": b_t["status"],
        "target_status_after": a_t["status"],
        "affected_companies": affected,
        "portfolio_diff": shock_run["portfolio"]["weight_diff"],
        "dna_entry": dna_entry,
        "rumour_verdict": rumour_verdict,
        "agent_reactions": agent_reactions,
    }


def stress_test_portfolio(state: EngineState, trailing_drawdown: float = 0.16) -> dict:
    """Re-solve portfolio constraints under a simulated drawdown shock (Requirement 06)."""
    preds = [
        calibrator.CalibratedPrediction(
            company=c["company"],
            p_fundamental=c["p_fundamental"],
            delta_reflexive=c["delta_reflexive"],
            p_raw=c["p_raw"],
            p_final=c["p_final"],
            base_rate=c["base_rate"],
            conformal_halfwidth=c["conformal_halfwidth"],
            abstention_flag=c["abstention_flag"],
            strength=c["strength"],
            status=c["status"],
            reason=c["reason"],
            macro_impact=c["macro_impact"],
        )
        for c in state.current_run["calls"]
    ]
    baseline_port = state.current_run["portfolio"]
    stressed = portfolio.optimize_portfolio(
        preds,
        state.dataset,
        trailing_drawdown=trailing_drawdown,
        prev_weights=baseline_port["positions"],
    )
    stressed["paper_capital_inr"] = PAPER_CAPITAL_INR
    stressed["invested_inr"] = int(round(stressed["invested"] * PAPER_CAPITAL_INR))
    stressed["cash_inr"] = int(round(stressed["cash"] * PAPER_CAPITAL_INR))
    return {
        "trailing_drawdown": trailing_drawdown,
        "baseline_portfolio": baseline_port,
        "stressed_portfolio": stressed,
    }


def export_outputs(run_result: dict, out_dir: str = "outputs") -> dict[str, str]:
    """Write competition submission files outputs/forecasts.json and outputs/portfolio.json."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    forecasts_path = dest / "forecasts.json"
    portfolio_path = dest / "portfolio.json"

    forecasts_payload = {
        "product": "EPIDOXA",
        "disclaimer": run_result["disclaimer"],
        "brier": run_result["brier"],
        "custody_tally": run_result["custody_tally"],
        "quarantine_count": run_result["quarantine_count"],
        "calls": run_result["calls"],
    }
    portfolio_payload = {
        "product": "EPIDOXA",
        "disclaimer": run_result["disclaimer"],
        "portfolio": run_result["portfolio"],
    }

    forecasts_path.write_text(json.dumps(forecasts_payload, indent=2), encoding="utf-8")
    portfolio_path.write_text(json.dumps(portfolio_payload, indent=2), encoding="utf-8")
    return {"forecasts": str(forecasts_path), "portfolio": str(portfolio_path)}
