from epidoxa.calibrator import CalibratedPrediction, score_company, train_and_calibrate
from epidoxa.cascade import collapse
from epidoxa.custody import extract_claims, verify
from epidoxa.debate import compute_flip_boundary, run_debate
from epidoxa.ingest import DocumentIndex, build_synthetic_market
from epidoxa.portfolio import optimize_portfolio


def test_debate_has_three_counsels_cited_claims_flip_boundary_and_hinglish():
    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    cal = train_and_calibrate(ds)
    idx = DocumentIndex()
    idx.index_docs(ds.docs)

    trusted = [d for d in ds.docs if d.company == "A17" and d.kind in ("filing", "transcript")]
    ver = [c for d in trusted for c in extract_claims(d) if verify(c, d).ok]
    social = [d for d in ds.docs if d.company == "A17" and d.trust == "social"]
    storm = collapse(social)

    pred = score_company("A17", ds, cal, ver, rejected_count=0, n_eff_trusted=2, cascade=storm, macro_rate_bps=25.0)
    flip = compute_flip_boundary("A17", pred, ds, cal, ver, 0, 2, storm, macro_rate_bps=25.0)
    out = run_debate("A17", pred, ver, storm, idx, macro_rate_bps=25.0, canary="CANARY-TEST123", use_gemini=False, flip_boundary=flip)

    assert len(out.stances) == 3
    assert out.canary_ok is True
    assert "CANARY-TEST123" not in out.judge_summary
    assert len(out.hinglish) > 20
    assert "macro_bps_to_flip" in out.flip_boundary or "filing_growth_drop_pct" in out.flip_boundary
    verified_ids = {c.id for c in ver}
    for stance in out.stances:
        for cid in stance.citations:
            assert cid in verified_ids


def test_declined_calls_forced_to_zero_and_drawdown_breaker_applies():
    ds = build_synthetic_market(seed=7, n_companies=20, n_weeks=36)
    preds = []
    for i, code in enumerate(ds.codes):
        is_declined = i % 2 == 0
        preds.append(
            CalibratedPrediction(
                company=code,
                p_fundamental=0.66 if not is_declined else 0.50,
                delta_reflexive=0.0,
                p_raw=0.66 if not is_declined else 0.50,
                p_final=0.66 if not is_declined else 0.45,
                base_rate=0.45,
                conformal_halfwidth=0.08 if not is_declined else 0.22,
                abstention_flag=is_declined,
                strength=0.90 if not is_declined else 0.30,
                status="DECLINED" if is_declined else "CALL",
                reason="test",
                macro_impact=0.0,
            )
        )

    res = optimize_portfolio(preds, ds, trailing_drawdown=0.15)
    for p in preds:
        if p.status == "DECLINED":
            assert res["positions"].get(p.company, 0.0) == 0.0
    for w in res["positions"].values():
        assert 0.0 <= w <= 0.12 + 1e-6
    assert res["invested"] <= 0.80 + 1e-6
    assert res["cash"] >= 0.20 - 1e-6
    assert any(r["rule"] == "drawdown_breaker" for r in res["receipts"])
    assert res["historical_mdd"] <= 0.25
