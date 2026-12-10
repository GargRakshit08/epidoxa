from pathlib import Path

from fastapi.testclient import TestClient

from epidoxa.api import create_app
from epidoxa.db import EpidoxaDatabase
from epidoxa.ingest import build_synthetic_market


def test_sqlite_database_persists_50_nse_companies_and_loads_roundtrip(tmp_path: Path):
    db_file = tmp_path / "test_epidoxa.db"
    db = EpidoxaDatabase(db_file)
    assert db.has_data() is False

    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    db.save_market(ds)
    assert db.has_data() is True

    stats = db.stats()
    assert stats["companies"] == 50
    assert stats["price_rows"] == 50 * 36
    assert stats["documents"] == len(ds.docs)

    loaded = db.load_market()
    assert len(loaded.codes) == 50
    assert len(loaded.prices_df) == 50 * 36
    assert len(loaded.docs) == len(ds.docs)


def test_api_exposes_db_stats_hindi_and_portfolio_stress_test():
    app = create_app()
    client = TestClient(app)

    db_stats = client.get("/api/db/stats")
    assert db_stats.status_code == 200
    assert db_stats.json()["companies"] == 50
    assert db_stats.json()["price_rows"] == 1800

    comp = client.get("/api/company/A37").json()
    assert "hindi" in comp["debate"]
    assert len(comp["debate"]["hindi"]) > 20

    stress = client.post("/api/portfolio/stress-test", json={"trailing_drawdown": 0.16})
    assert stress.status_code == 200
    s_json = stress.json()
    assert s_json["stressed_portfolio"]["cash"] > s_json["baseline_portfolio"]["cash"]
    assert any(r["rule"] == "drawdown_breaker" for r in s_json["stressed_portfolio"]["receipts"])
