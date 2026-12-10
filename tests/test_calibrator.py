from epidoxa.calibrator import score_company, train_and_calibrate
from epidoxa.cascade import collapse
from epidoxa.custody import extract_claims, verify
from epidoxa.ingest import build_synthetic_market


def test_walk_forward_platt_calibration_improves_or_matches_uncalibrated():
    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    cal = train_and_calibrate(ds)
    assert 0.0 < cal.brier_calibrated < 0.30
    assert cal.brier_calibrated <= cal.brier_uncalibrated + 0.005
    assert len(cal.fold_scores) == 5
    assert len(cal.reliability_bins) >= 3
    assert cal.conformal_q > 0.0


def test_rbi_macro_shock_differentiates_sectors():
    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    cal = train_and_calibrate(ds)

    nbfc_code = next(c for c in ds.codes if ds.meta[c]["sector"] == "NBFC")
    it_code = next(c for c in ds.codes if ds.meta[c]["sector"] == "IT")

    def _run_code(code: str, rate_bps: float):
        docs = [d for d in ds.docs if d.company == code and d.kind in ("filing", "transcript")]
        ver = [verify(cl, d) for d in docs for cl in extract_claims(d)]
        ver = [c for c in ver if c.ok]
        cas = collapse(docs)
        return score_company(code, ds, cal, ver, rejected_count=0, n_eff_trusted=cas.n_eff, cascade=None, macro_rate_bps=rate_bps)

    nbfc_0 = _run_code(nbfc_code, 0.0)
    nbfc_hike = _run_code(nbfc_code, +50.0)
    it_0 = _run_code(it_code, 0.0)
    it_hike = _run_code(it_code, +50.0)

    assert nbfc_hike.p_raw < nbfc_0.p_raw
    assert it_hike.p_raw >= it_0.p_raw


def test_echo_storm_widens_conformal_band_and_bounds_reflexive_delta():
    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    cal = train_and_calibrate(ds)
    trusted = [d for d in ds.docs if d.company == "A17" and d.kind in ("filing", "transcript")]
    ver = [verify(cl, d) for d in trusted for cl in extract_claims(d) if verify(cl, d).ok]
    social = [d for d in ds.docs if d.company == "A17" and d.trust == "social"]
    storm = collapse(social)

    calm_pred = score_company("A17", ds, cal, ver, rejected_count=0, n_eff_trusted=2, cascade=None, macro_rate_bps=25.0)
    storm_pred = score_company("A17", ds, cal, ver, rejected_count=0, n_eff_trusted=2, cascade=storm, macro_rate_bps=25.0)

    assert storm_pred.p_fundamental == calm_pred.p_fundamental
    assert abs(storm_pred.delta_reflexive) <= 0.05
    assert storm_pred.conformal_halfwidth > calm_pred.conformal_halfwidth


def test_declined_call_reverts_to_base_rate():
    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    cal = train_and_calibrate(ds)
    pred = score_company("A17", ds, cal, ver_claims=[], rejected_count=4, n_eff_trusted=0, cascade=None, macro_rate_bps=0.0)
    assert pred.status == "DECLINED"
    assert pred.p_final == pred.base_rate
