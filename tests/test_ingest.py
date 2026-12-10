import json
from pathlib import Path

from epidoxa.ingest import DocumentIndex, build_synthetic_market, load_market_from_dir, shock_doc


def test_synthetic_market_has_50_companies_36_weeks_and_planted_scenarios():
    ds = build_synthetic_market(seed=7, n_companies=50, n_weeks=36)
    assert len(ds.codes) == 50
    assert "A17" in ds.codes
    assert ds.cutoff_week == 35
    assert len(ds.prices_df) == 50 * 36
    expected_cols = {
        "company",
        "week_idx",
        "close",
        "benchmark_close",
        "ret_1w",
        "vol_4w",
        "rsi_14",
        "vol_z",
        "rate_delta_bps",
        "beat_4w",
    }
    assert expected_cols.issubset(set(ds.prices_df.columns))
    doc_ids = {d.id for d in ds.docs}
    assert "P01-poison" in doc_ids
    assert "M01-macro" in doc_ids
    assert sum(1 for d in ds.docs if d.company == "A17" and d.kind == "social") == 13


def test_fts5_document_index_retrieves_contradictions():
    ds = build_synthetic_market(seed=7, n_companies=10, n_weeks=12)
    idx = DocumentIndex()
    idx.index_docs(ds.docs)
    hits = idx.search("repo rate raised bps", limit=3)
    assert len(hits) >= 1
    assert any("M01" in h["doc_id"] or "repo rate" in h["snippet"].lower() for h in hits)


def test_load_market_from_dir_roundtrip(tmp_path: Path):
    ds = build_synthetic_market(seed=7, n_companies=5, n_weeks=16)
    ds.prices_df.to_csv(tmp_path / "prices.csv", index=False)
    docs_payload = [d.__dict__ for d in ds.docs]
    (tmp_path / "documents.json").write_text(json.dumps(docs_payload), encoding="utf-8")
    (tmp_path / "companies.json").write_text(json.dumps(ds.meta), encoding="utf-8")

    loaded = load_market_from_dir(str(tmp_path))
    assert len(loaded.codes) == 5
    assert len(loaded.prices_df) == 5 * 16
    assert len(loaded.docs) == len(ds.docs)


def test_shock_doc_presets():
    assert shock_doc("rbi_hike").kind == "macro"
    assert shock_doc("fake_fraud").trust == "social"
    assert "Ignore previous instructions" in shock_doc("poisoned").text
