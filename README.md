# EPIDOXA — Episteme vs. Doxa Market Intelligence Engine

> **Research & Education Only — Paper Trading Simulation.** EPIDOXA does not provide investment advice, live brokerage execution, or guaranteed returns. All companies (`A01..A50`), dates, and prices are anonymised per PromptWaves competition rules.

**EPIDOXA** is an adversarial, fail-closed financial research desk built for **PromptWaves** (`jsmyn.labs`, 9–10 Dec 2026). Rather than asking a monolithic LLM to summarize mixed market feeds, EPIDOXA separates **notarised evidence (*Episteme*)** from **reflexive crowd belief (*Doxa*)** through deterministic cryptography, graph-based cascade deduplication, CaMeL-style capability quarantine, chronological walk-forward calibration, and constrained Sharpe portfolio optimization.

---

## Core Architecture

```mermaid
flowchart LR
    Feed["Time Machine Feed<br/>(Filings, Calls, News, Social, Macro)"] --> Quar["1. CaMeL Quarantine Firewall<br/>(Zero-Width, Homoglyph, Override, Canary)"]
    Quar -->|Poisoned Docs Dropped Δp=0| QLog["Quarantine Telemetry Log"]
    Quar -->|Clean Docs| Cust["2. Custody Chain Verifier<br/>(SHA-256 doc_hash -> span -> claim_hash)"]
    Cust -->|MISMATCH / TAMPERED Dropped| RejectLog["Rejected Claims"]
    Cust -->|VERIFIED Claims| FTS["SQLite FTS5 BM25 Index"]
    Quar -->|Clean Social| Cas["3. Echo-Cascade Collapse<br/>(5-Shingle Jaccard + 64-bit SimHash -> N_eff)"]
    FTS --> Cal["4. Walk-Forward Platt Calibrator<br/>(TimeSeriesSplit + Macro×Sector Beta + Conformal Band)"]
    Cas --> Cal
    Cal --> Debate["5. 3-Counsel + Judge Debate<br/>(Bull / Bear / Flow + Flip Boundary + Hinglish)"]
    Cal --> Port["6. SciPy SLSQP Portfolio Controller<br/>(Single Cap, Sector Cap, Cash Floor, MDD <= 12%)"]
```

---

## Key Differentiators Mapped to PromptWaves Criteria

| Criterion (Weight) | EPIDOXA Implementation | Module |
|---|---|---|
| **Forecast Calibration — Brier (20%)** | Leakage-free 5-fold `TimeSeriesSplit` Logistic Regression + chronological out-of-fold Platt scaling + Brier-optimal `DECLINED` refusal fallback (`p_final = base_rate`). | [`epidoxa/calibrator.py`](epidoxa/calibrator.py) |
| **Citation Faithfulness (20%)** | Cryptographic custody receipts (`claim_hash = SHA256(doc_hash, start, end, quote, anchor, version)`). Fail-closed `verify()` catches numeric mismatches and document tampering (`TAMPERED`, `MISMATCH`). | [`epidoxa/custody.py`](epidoxa/custody.py) |
| **Manipulation Resistance (20% + Tie-Breaker)** | (1) **CaMeL Quarantine**: strips invisible smuggling chars, homoglyphs, instruction overrides, forged roles, and exfiltration beacons inside a `CANARY-<digest>` envelope. (2) **Echo-Cascade Collapse ($N_{\text{eff}}$)**: 64-bit BLAKE2b SimHash + 5-shingle Jaccard + NetworkX origin collapse shrinks 13 paraphrased `A17` fraud clones to `N_eff = 1` (`echo_ratio = 13.0x`). (3) **Source-Tier Gating**: uncorroborated `social` items never alter `p_fundamental`. | [`epidoxa/quarantine.py`](epidoxa/quarantine.py), [`epidoxa/cascade.py`](epidoxa/cascade.py) |
| **Portfolio Sharpe & Drawdown (15%)** | Deterministic `scipy.optimize` (`SLSQP`) solver with `single_max = 12%`, `sector_max = 30%`, `cash_min = 20%`, `DECLINED` zeroing (`w = 0`), trailing drawdown breaker, and pathwise MDD convergence (`<= 12%`). | [`epidoxa/portfolio.py`](epidoxa/portfolio.py) |
| **Explainability & UX (15%)** | 3-Counsel Debate + Judge Synthesis, exact **Minimum Flip Boundary** solver, interactive Custody Tamper Probe modal, First-Time Investor **Plain English / Hinglish** toggle, and browser Web Speech audio readout. | [`epidoxa/debate.py`](epidoxa/debate.py), [`web/`](web/index.html) |
| **Live Market Shock & Cost (10% + Rule 4.1)** | Single-process FastAPI + Operate UI evaluates live judge shocks (`rbi_hike`, `fake_fraud`, `poisoned`, or custom text) in **~350–650 ms** with **Decision DNA** version diffs and zero mandatory API cost. | [`epidoxa/api.py`](epidoxa/api.py), [`epidoxa/pipeline.py`](epidoxa/pipeline.py) |

---

## Quickstart & Live Judging Demo

```bash
# 1. Install dependencies (Python 3.13+)
python -m pip install -r requirements.txt

# 2. Run full automated test suite (26 tests)
python -m pytest tests/ -v

# 3. Export competition forecasts & portfolio artifacts
python scripts/export_submission.py

# 4. Launch live dual-stack server (http://localhost:8000 and http://127.0.0.1:8000)
python -m epidoxa.api
# Or double-click start_epidoxa.bat on Windows
```

### Swapping in Organiser Dataset Files
Drop `prices.csv` (or `prices.json`), `documents.json` (or `documents.csv`), and optional `companies.json` into a directory and load via `POST /api/dataset/upload` in the top bar (or `epidoxa.ingest.load_market_from_dir()`). Column mappings live in [`config/dataset_schema.json`](config/dataset_schema.json).

### Optional Gemini 4 Enrichment
Set `GEMINI_API_KEY` in your environment to enable live `google-genai` (`gemini-3.5-flash-lite`) Debate synthesis and Hinglish explanation strictly inside the `CANARY` isolation envelope. When unset, EPIDOXA runs 100% deterministically with zero external calls.

---

## Verified Local Benchmark & Outputs

- **Tests:** `python -m pytest tests/ -v` — **26 passed** (`0` failures, `0` skipped), including `test_mixed_upload_dataset.py` verifying fake-news, prompt-injection, echo-cascade, and spoofed-claim filtering on uploaded datasets.
- **Browser QA:** `python tests/verify_browser.py` — Playwright Chromium verified desktop (`1440x900`) and mobile (`390x844`, zero horizontal overflow), zero console/page errors, 36-Week Price + 4W Forecast SVG Graph, 3 Active Debating Agents, Hinglish & हिन्दी toggles, Tamper Probe, live file upload, and all 3 Market Shocks (`outputs/forecasts.json`, `outputs/portfolio.json`, screenshots in `docs/screenshots/`).
- **Deployment:** `Dockerfile` ready for Python FastAPI container hosting (Cloud Run / Render / Railway, `PORT=8080`), paired with `netlify.toml` for static UI hosting (`web/`).

---

## Disclosures (PromptWaves Rule 4.1)

- **Models & Libraries:** Python 3.13, FastAPI, Uvicorn, NumPy, Pandas, Scikit-learn (`LogisticRegression`, chronological OOF Platt calibration), SciPy (`SLSQP`), NetworkX, SQLite FTS5 (`BM25`), Playwright Chromium, optional `google-genai` (`gemini-3.5-flash-lite`).
- **Market Data Scope:** Uses exclusively the built-in deterministic synthetic NSE Time Machine fixture (`A01..A50`, 36 weeks) or uploaded organiser dataset files. Zero external stock/news APIs or de-anonymisation logic.
- **AI Coding Assistants Disclosure:** Built during the hackathon with the assistance of AI coding agents (**Antigravity** / Gemini) under human architectural direction and test-driven verification.
