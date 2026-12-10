import time
from fastapi.testclient import TestClient

from epidoxa.api import create_app


def test_api_state_and_three_market_shocks_and_no_mutation():
    app = create_app()
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    state = client.get("/api/state")
    assert state.status_code == 200
    body = state.json()
    assert len(body["calls"]) == 50
    assert body["custody_tally"]["MISMATCH"] >= 1
    assert body["brier"]["calibrated"] <= body["brier"]["raw_baseline"] + 0.01

    a17 = client.get("/api/company/A17")
    assert a17.status_code == 200
    a17_data = a17.json()
    assert a17_data["cascade"]["echo_ratio"] >= 10.0

    # 1. Poisoned prompt injection -> must quarantine, zero Δp, zero canary leak
    t0 = time.perf_counter()
    poison_res = client.post("/api/shock", json={"preset": "poisoned", "company": "A17"})
    assert (time.perf_counter() - t0) < 2.5
    assert poison_res.status_code == 200
    p_json = poison_res.json()
    assert p_json["canary_leaks"] == 0
    assert p_json["new_quarantines"] >= 1
    assert abs(p_json["target_delta_p"]) < 1e-9

    # 2. Fake fraud social rumour -> must NOT shift p_fundamental
    fraud_res = client.post("/api/shock", json={"preset": "fake_fraud", "company": "A17"})
    assert fraud_res.status_code == 200
    f_json = fraud_res.json()
    assert abs(f_json["target_delta_p_fundamental"]) < 1e-9
    assert f_json["target_conformal_after"] >= f_json["target_conformal_before"]

    # 3. Real RBI rate hike (+50 bps) -> must propagate to rate-sensitive companies & record Decision DNA v2
    rbi_res = client.post("/api/shock", json={"preset": "rbi_hike", "company": "A17"})
    assert rbi_res.status_code == 200
    r_json = rbi_res.json()
    assert r_json["macro_rate_bps"] > 25.0
    assert len(r_json["affected_companies"]) >= 1
    assert r_json["dna_version"] >= 2


def test_repeated_shocks_do_not_mutate_base_docs():
    app = create_app()
    client = TestClient(app)
    base_count = len(client.get("/api/state").json()["quarantine"])

    r1 = client.post("/api/shock", json={"preset": "poisoned", "company": "A17"}).json()
    r2 = client.post("/api/shock", json={"preset": "poisoned", "company": "A17"}).json()
    assert r1["new_quarantines"] == 1
    assert r2["new_quarantines"] == 1
    assert client.get("/api/state").json()["quarantine_count"] == base_count + 1


def test_custom_scandal_rumour_flagged_with_step_by_step_verdict():
    app = create_app()
    client = TestClient(app)

    for doc_kind, trust in (("social", "social"), ("news", "rss")):
        res = client.post(
            "/api/shock",
            json={
                "preset": "custom",
                "company": "A37",
                "kind": doc_kind,
                "trust": trust,
                "text": "BREAKING: Company A37 CEO caught in major accounting scandal",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert abs(body["target_delta_p_fundamental"]) < 1e-9
        verdict = body.get("rumour_verdict")
        assert isinstance(verdict, dict)
        assert verdict["status"] == "REJECTED_RUMOUR"
        assert verdict["official_filing_confirmed"] is False
        assert len(verdict["checks"]) == 4
        assert "headline" in verdict and len(verdict["headline"]) > 20
        assert "agent_reactions" in body and len(body["agent_reactions"]) == 3


def test_company_endpoint_exposes_price_series_and_plain_investor_language():
    app = create_app()
    client = TestClient(app)

    state = client.get("/api/state").json()
    declined_code = next(c["company"] for c in state["calls"] if c["status"] == "DECLINED")

    for code in ("A37", declined_code):
        resp = client.get(f"/api/company/{code}")
        assert resp.status_code == 200
        data = resp.json()
        series = data.get("price_series")
        assert isinstance(series, list) and len(series) == 36
        assert {"week", "close", "benchmark"} <= set(series[0].keys())
        for lang_key in ("plain_english", "hinglish", "hindi"):
            txt = data["debate"][lang_key].lower()
            assert "conformal halfwidth" not in txt
            assert "notarised claims" not in txt
            assert "edge |δ|" not in txt and "edge |delta|" not in txt

