"""Persistent SQLite + FTS5 database backing all 50 NSE companies, prices, documents, claims, and Decision DNA."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from .custody import Doc
from .ingest import MarketDataset, enrich_price_features

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "epidoxa.db"


class EpidoxaDatabase:
    """Thread-safe persistent SQLite store with FTS5 indexing for the 50 NSE universe."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    company TEXT PRIMARY KEY,
                    sector TEXT NOT NULL,
                    sector_full TEXT NOT NULL,
                    cap_tier TEXT NOT NULL,
                    last_price_inr REAL NOT NULL,
                    ret_4w_pct REAL NOT NULL,
                    excess_4w_pct REAL NOT NULL,
                    growth REAL NOT NULL,
                    margin REAL NOT NULL,
                    debt REAL NOT NULL,
                    rev REAL NOT NULL,
                    hist REAL NOT NULL,
                    outcome INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS prices (
                    company TEXT NOT NULL,
                    week_idx INTEGER NOT NULL,
                    close REAL NOT NULL,
                    benchmark_close REAL NOT NULL,
                    volume REAL NOT NULL,
                    rate_delta_bps REAL NOT NULL,
                    growth_feat REAL NOT NULL,
                    margin_feat REAL NOT NULL,
                    debt_feat REAL NOT NULL,
                    PRIMARY KEY (company, week_idx)
                );
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    source TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    text TEXT NOT NULL,
                    company TEXT NOT NULL,
                    trust TEXT NOT NULL,
                    week_idx INTEGER NOT NULL,
                    is_shock INTEGER NOT NULL DEFAULT 0
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
                    doc_id UNINDEXED, company UNINDEXED, kind UNINDEXED, trust UNINDEXED, text
                );
                CREATE TABLE IF NOT EXISTS decision_dna (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    version INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    trigger_text TEXT NOT NULL,
                    macro_rate_bps REAL NOT NULL,
                    brier_calibrated REAL NOT NULL,
                    invested REAL NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )

    def has_data(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM companies").fetchone()
            return bool(row and row["cnt"] > 0)

    def save_market(self, dataset: MarketDataset) -> None:
        """Persist full 50-company market universe, prices, and documents into SQLite."""
        with self._connect() as conn:
            conn.execute("DELETE FROM companies")
            conn.execute("DELETE FROM prices")
            conn.execute("DELETE FROM documents")
            conn.execute("DELETE FROM documents_fts")

            comp_rows = []
            for code in dataset.codes:
                m = dataset.meta[code]
                comp_rows.append(
                    (
                        code,
                        m["sector"],
                        m.get("sector_full", m["sector"]),
                        m.get("cap_tier", "Mid Cap"),
                        float(m.get("last_price_inr", 0.0)),
                        float(m.get("ret_4w_pct", 0.0)),
                        float(m.get("excess_4w_pct", 0.0)),
                        float(m["growth"]),
                        float(m["margin"]),
                        float(m["debt"]),
                        float(m["rev"]),
                        float(m["hist"]),
                        1 if m["outcome"] else 0,
                    )
                )
            conn.executemany(
                "INSERT INTO companies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                comp_rows,
            )

            price_rows = [
                (
                    str(r["company"]),
                    int(r["week_idx"]),
                    float(r["close"]),
                    float(r["benchmark_close"]),
                    float(r["volume"]),
                    float(r["rate_delta_bps"]),
                    float(r["growth_feat"]),
                    float(r["margin_feat"]),
                    float(r["debt_feat"]),
                )
                for _, r in dataset.prices_df.iterrows()
            ]
            conn.executemany(
                "INSERT INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                price_rows,
            )

            doc_rows = [
                (d.id, d.kind, d.source, d.domain, d.ts, d.text, d.company, d.trust, int(d.week_idx), 0)
                for d in dataset.docs
            ]
            conn.executemany(
                "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                doc_rows,
            )
            conn.executemany(
                "INSERT INTO documents_fts(doc_id, company, kind, trust, text) VALUES (?, ?, ?, ?, ?)",
                [(d.id, d.company, d.kind, d.trust, d.text) for d in dataset.docs],
            )
            conn.commit()

    def load_market(self, source_mode: str = "sqlite_db") -> MarketDataset:
        """Load the full 50-company NSE universe and documents directly from SQLite."""
        with self._connect() as conn:
            comp_rows = conn.execute("SELECT * FROM companies ORDER BY company").fetchall()
            codes = [r["company"] for r in comp_rows]
            meta = {
                r["company"]: {
                    "sector": r["sector"],
                    "sector_full": r["sector_full"],
                    "cap_tier": r["cap_tier"],
                    "last_price_inr": r["last_price_inr"],
                    "ret_4w_pct": r["ret_4w_pct"],
                    "excess_4w_pct": r["excess_4w_pct"],
                    "growth": r["growth"],
                    "margin": r["margin"],
                    "debt": r["debt"],
                    "rev": r["rev"],
                    "hist": r["hist"],
                    "outcome": bool(r["outcome"]),
                }
                for r in comp_rows
            }
            prices_raw = pd.read_sql_query("SELECT * FROM prices ORDER BY company, week_idx", conn)
            prices_df = enrich_price_features(prices_raw, meta)
            doc_rows = conn.execute("SELECT * FROM documents WHERE is_shock = 0 ORDER BY doc_id").fetchall()
            docs = [
                Doc(
                    id=r["doc_id"],
                    kind=r["kind"],
                    source=r["source"],
                    domain=r["domain"],
                    ts=r["ts"],
                    text=r["text"],
                    company=r["company"],
                    trust=r["trust"],
                    week_idx=int(r["week_idx"]),
                )
                for r in doc_rows
            ]
        cutoff = int(prices_df["week_idx"].max()) if len(prices_df) else 0
        return MarketDataset(
            codes=codes,
            meta=meta,
            docs=docs,
            prices_df=prices_df,
            cutoff_week=cutoff,
            base_macro_bps=25.0,
            source_mode=source_mode,
        )

    def log_dna(self, entry: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO decision_dna (version, timestamp, trigger_text, macro_rate_bps, brier_calibrated, invested, payload_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    int(entry["version"]),
                    str(entry["timestamp"]),
                    str(entry["trigger"]),
                    float(entry["macro_rate_bps"]),
                    float(entry["brier_calibrated"]),
                    float(entry["invested"]),
                    json.dumps(entry),
                ),
            )
            conn.commit()

    def stats(self) -> dict:
        with self._connect() as conn:
            c_cnt = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
            p_cnt = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
            d_cnt = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            dna_cnt = conn.execute("SELECT COUNT(*) FROM decision_dna").fetchone()[0]
        return {
            "engine": "SQLite + FTS5",
            "db_path": str(self.db_path),
            "companies": int(c_cnt),
            "price_rows": int(p_cnt),
            "documents": int(d_cnt),
            "dna_records": int(dna_cnt),
        }
