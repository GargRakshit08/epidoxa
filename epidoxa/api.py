"""FastAPI application exposing EPIDOXA endpoints, live Market Shock injector, and static web console."""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import custody
from .ingest import build_synthetic_market, load_market_from_dir, shock_doc
from .pipeline import EngineState, apply_shock, export_outputs, init_engine, stress_test_portfolio

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class ShockRequest(BaseModel):
    preset: str = "fake_fraud"  # rbi_hike | rbi_cut | fake_fraud | poisoned | custom
    company: str = "A17"
    text: str = ""
    kind: str = "social"
    trust: str = "social"


class TamperCheckRequest(BaseModel):
    doc_id: str
    claim_id: str
    mutated_text: str


class StressTestRequest(BaseModel):
    trailing_drawdown: float = 0.16


def create_app() -> FastAPI:
    app = FastAPI(title="EPIDOXA Market Intelligence Engine", version="0.1.0")
    use_gemini = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    state: EngineState = init_engine(enable_gemini=use_gemini)
    state_lock = threading.Lock()

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.middleware("http")
    async def no_cache_static(request: Request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    @app.get("/")
    def root():
        index = WEB_DIR / "index.html"
        if index.exists():
            return FileResponse(str(index))
        return {"product": "EPIDOXA", "docs": "/docs"}

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "product": "EPIDOXA",
            "source_mode": state.dataset.source_mode,
            "companies": len(state.dataset.codes),
            "gemini_enabled": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
            "canary_leaks": state.current_run["canary_leaks"],
        }

    @app.get("/api/state")
    def get_state():
        r = state.current_run
        return {
            "product": r["product"],
            "run_id": r["run_id"],
            "elapsed_ms": r["elapsed_ms"],
            "canary_leaks": r["canary_leaks"],
            "macro_rate_bps": r["macro_rate_bps"],
            "disclaimer": r["disclaimer"],
            "quarantine": r["quarantine"],
            "quarantine_count": r["quarantine_count"],
            "custody_tally": r["custody_tally"],
            "brier": r["brier"],
            "cascades": r["cascades"],
            "calls": r["calls"],
            "called_count": r["called_count"],
            "declined_count": r["declined_count"],
            "portfolio": r["portfolio"],
            "dna_history": state.dna_history,
            "db_stats": state.db.stats() if state.db else {},
        }

    @app.get("/api/db/stats")
    def db_stats():
        return state.db.stats() if state.db else {"engine": "memory"}

    @app.post("/api/portfolio/stress-test")
    def portfolio_stress_test(req: StressTestRequest):
        return stress_test_portfolio(state, trailing_drawdown=req.trailing_drawdown)

    @app.get("/api/company/{code}")
    def get_company(code: str):
        r = state.current_run
        call = next((c for c in r["calls"] if c["company"] == code), None)
        if call is None:
            raise HTTPException(status_code=404, detail=f"Unknown company code: {code}")
        claims = r["claims_by_company"].get(code, [])
        doc_ids = {cl["doc_id"] for cl in claims}
        docs = [
            d
            for d in r["docmap"].values()
            if d["company"] == code or d["id"] in doc_ids or d["kind"] == "macro"
        ]
        comp_df = state.dataset.prices_df[state.dataset.prices_df["company"] == code].sort_values("week_idx")
        price_series = [
            {
                "week": int(row["week_idx"]) + 1,
                "close": round(float(row["close"]), 2),
                "benchmark": round(float(row["benchmark_close"]), 2),
            }
            for _, row in comp_df.iterrows()
        ]
        return {
            "company": code,
            "call": call,
            "cascade": r["cascades"].get(code),
            "claims": claims,
            "debate": r["debates"].get(code),
            "docs": docs,
            "price_series": price_series,
            "disclaimer": r["disclaimer"],
        }

    @app.post("/api/shock")
    def post_shock(req: ShockRequest):
        doc = shock_doc(
            kind=req.preset,
            company=req.company,
            text=req.text,
            doc_kind=req.kind,
            trust=req.trust,
        )
        with state_lock:
            return apply_shock(
                state,
                doc,
                target_company=req.company,
                enable_gemini=bool(os.environ.get("GEMINI_API_KEY", "").strip()),
            )

    @app.post("/api/reset")
    def post_reset():
        state.current_run = state.base_run
        return {"status": "reset", "run_id": state.base_run["run_id"]}

    @app.post("/api/verify-tamper")
    def verify_tamper(req: TamperCheckRequest):
        r = state.current_run
        raw_doc = r["docmap"].get(req.doc_id)
        if not raw_doc:
            raise HTTPException(status_code=404, detail="Document not found")
        claim_dict = next(
            (cl for cl_list in r["claims_by_company"].values() for cl in cl_list if cl["id"] == req.claim_id),
            None,
        )
        if not claim_dict:
            raise HTTPException(status_code=404, detail="Claim not found")

        probed_doc = custody.Doc(
            id=raw_doc["id"],
            kind=raw_doc["kind"],
            source=raw_doc["source"],
            domain=raw_doc["domain"],
            ts=raw_doc["ts"],
            text=req.mutated_text,
            company=raw_doc["company"],
            trust=raw_doc["trust"],
        )
        probed_claim = custody.Claim(
            id=claim_dict["id"],
            doc_id=claim_dict["doc_id"],
            company=raw_doc["company"],
            metric=claim_dict["metric"],
            value=claim_dict["value"],
            unit=claim_dict["unit"],
            start=claim_dict["start"],
            end=claim_dict["end"],
            quote=claim_dict["quote"],
            anchor=claim_dict["anchor"],
            doc_hash=claim_dict["doc_hash"],
        )
        checked = custody.verify(probed_claim, probed_doc)
        return {"claim_id": checked.id, "status": checked.status, "note": checked.note, "ok": checked.ok}

    def _build_upload_audit(run_dict: dict, ds) -> dict:
        tally = run_dict["custody_tally"]
        rejected_n = int(tally.get("MISMATCH", 0) + tally.get("TAMPERED", 0) + tally.get("UNVERIFIABLE", 0))
        return {
            "total_docs": len(ds.docs),
            "quarantined_docs": [
                {
                    "doc_id": q["doc_id"],
                    "company": q["company"],
                    "why": "; ".join(f["why"] for f in q["findings"]),
                }
                for q in run_dict["quarantine"]
            ],
            "echo_storms": [
                {
                    "company": code,
                    "raw_sources": c["raw_sources"],
                    "n_eff": c["n_eff"],
                    "echo_ratio": c["echo_ratio"],
                }
                for code, c in run_dict["cascades"].items()
                if c["echo_ratio"] >= 3.0
            ],
            "verified_claims_count": int(tally.get("VERIFIED", 0)),
            "rejected_claims_count": rejected_n,
            "accepted_calls": [c["company"] for c in run_dict["calls"] if c["status"] == "CALL"],
            "refused_junk_companies": [c["company"] for c in run_dict["calls"] if c["status"] == "DECLINED"],
        }

    @app.post("/api/dataset/upload")
    async def upload_dataset(files: list[UploadFile]):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                for f in files:
                    fname = Path(f.filename or "data.csv").name
                    (Path(tmp) / fname).write_bytes(await f.read())
                ds = load_market_from_dir(tmp)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (ValueError, KeyError, json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid dataset upload: {exc}") from exc

        fresh = init_engine(ds, enable_gemini=bool(os.environ.get("GEMINI_API_KEY", "").strip()))
        with state_lock:
            state.dataset = fresh.dataset
            state.cal_result = fresh.cal_result
            state.base_run = fresh.base_run
            state.current_run = fresh.current_run
            state.dna_history = fresh.dna_history
            state.db = fresh.db
        return {
            "status": "loaded",
            "companies": len(state.dataset.codes),
            "company_codes": state.dataset.codes,
            "source_mode": state.dataset.source_mode,
            "audit": _build_upload_audit(state.current_run, state.dataset),
        }

    @app.post("/api/dataset/restore-default")
    def restore_default_dataset():
        ds = build_synthetic_market()
        fresh = init_engine(ds, enable_gemini=bool(os.environ.get("GEMINI_API_KEY", "").strip()))
        with state_lock:
            state.dataset = fresh.dataset
            state.cal_result = fresh.cal_result
            state.base_run = fresh.base_run
            state.current_run = fresh.current_run
            state.dna_history = fresh.dna_history
            state.db = fresh.db
        return {
            "status": "restored",
            "companies": len(state.dataset.codes),
            "company_codes": state.dataset.codes,
            "source_mode": state.dataset.source_mode,
        }

    @app.get("/api/export")
    def get_export():
        paths = export_outputs(state.current_run)
        return {"status": "exported", "paths": paths}

    return app


app = create_app()


def main(port: int = 8000) -> None:
    """Serve EPIDOXA on both IPv4 (127.0.0.1) and IPv6 (::1) so localhost works in every Windows browser."""
    import socket
    import uvicorn

    sockets = []
    for family, addr in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((addr, port))
            sock.listen(128)
            sock.setblocking(False)
            sockets.append(sock)
        except OSError:
            pass
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="info")
    uvicorn.Server(config).run(sockets=sockets or None)


if __name__ == "__main__":
    main(int(os.environ.get("PORT", "8000")))
