from pathlib import Path

from fastapi.testclient import TestClient

from epidoxa.api import create_app
from scripts.generate_mixed_dataset import OUT_DIR, build_mixed_dataset


def test_upload_mixed_real_and_fake_dataset_flags_garbage_without_hallucinating():
    build_mixed_dataset(OUT_DIR)
    app = create_app()
    client = TestClient(app)

    # 1. Multi-file upload (prices.csv + companies.json + documents.csv)
    files = [
        ("files", ("prices.csv", (OUT_DIR / "prices.csv").read_bytes(), "text/csv")),
        ("files", ("companies.json", (OUT_DIR / "companies.json").read_bytes(), "application/json")),
        ("files", ("documents.csv", (OUT_DIR / "documents.csv").read_bytes(), "text/csv")),
    ]
    try:
        res = client.post("/api/dataset/upload", files=files)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "loaded"
        assert body["companies"] == 12
        assert set(body["company_codes"]) == {f"X{i:02d}" for i in range(1, 13)}

        audit = body["audit"]
        # Blocked prompt injections + guaranteed return scams (X05, X07, X09)
        q_companies = {q["company"] for q in audit["quarantined_docs"]}
        assert {"X05", "X07", "X09"} <= q_companies

        # Flagged echo rumour storms (X06 scandal mixed, X08 pure scandal storm)
        echo_companies = {e["company"] for e in audit["echo_storms"]}
        assert {"X06", "X08"} <= echo_companies

        # Caught hallucinated claims (X05 spoofed 185%, X09 spoofed 420%)
        assert audit["rejected_claims_count"] >= 2

        # Junk / fake-only stocks must NEVER receive a BUY/CALL or paper money
        assert {"X07", "X08", "X09", "X10"} <= set(audit["refused_junk_companies"])

        state = client.get("/api/state").json()
        calls_by_code = {c["company"]: c for c in state["calls"]}
        for junk in ("X07", "X08", "X09", "X10"):
            assert calls_by_code[junk]["status"] == "DECLINED"
            assert calls_by_code[junk]["paper_inr"] == 0

        # Mixed real+attack stock X05 must preserve clean real filings & drop the hallucinated 185% claim
        x05 = client.get("/api/company/X05").json()
        assert len([cl for cl in x05["claims"] if cl["ok"]]) >= 3
        assert len([cl for cl in x05["claims"] if not cl["ok"]]) >= 1

        # 2. Single-file bundle upload (mixed_market_bundle.json)
        res2 = client.post(
            "/api/dataset/upload",
            files=[("files", ("mixed_market_bundle.json", (OUT_DIR / "mixed_market_bundle.json").read_bytes(), "application/json"))],
        )
        assert res2.status_code == 200
        assert res2.json()["companies"] == 12
    finally:
        # 3. Restore default 50 NSE dataset cleanly
        res3 = client.post("/api/dataset/restore-default")
        assert res3.status_code == 200
        assert res3.json()["companies"] == 50
