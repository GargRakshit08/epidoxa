# EPIDOXA Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (or execute via `workflows/build_epidoxa.py` using `run_workflow`) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build **EPIDOXA**, a fail-closed, calibrated market intelligence engine and live operator console satisfying every scoring requirement in `PromptWaves Participant Handbook.pdf`.

**Architecture:** Deterministic trust core (CaMeL canary sanitizer, cryptographic span-locked custody verification, SimHash/Jaccard $N_{\text{eff}}$ cascade collapse, SQLite FTS5 BM25 index), leakage-free walk-forward `TimeSeriesSplit` Platt calibrator + conformal abstention + RBI macro×sector beta propagation, `scipy.optimize` (`SLSQP`) constrained portfolio optimizer, 3-Counsel + Judge debate with Minimum Flip Boundary & optional Gemini 4 / Hinglish translation, served via single-process FastAPI + Operate-mode `web/` UI.

**Tech Stack:** Python 3.13, FastAPI, Uvicorn, Pydantic, NumPy, Pandas, Scikit-learn, SciPy, NetworkX, SQLite FTS5, Google GenAI (`google-genai >= 3.5.0`, optional zero-key fallback), Semantic HTML/CSS/ES Modules, Pytest, Playwright Chromium.

**Spec:** `docs/superpowers/specs/2026-12-10-epidoxa-design.md`

## Global Constraints

- Always invoke Python as `python` (Python 3.13.14 on Windows), never `python3`.
- Paper trading & education/research only: every output, API payload, UI footer, and README carries risk disclosures and zero promised-return claims.
- Zero external market data fetching; zero de-anonymisation logic.
- Quarantine is fail-closed: `injection_detected=True` drops the document (`Δp = 0`); canary leakage fails the run.
- Uncorroborated `social` items (`N_eff < 2`) cannot alter `p_fundamental`; they only bound `Delta_reflexive` within `[-0.05, +0.05]` and widen `conformal_halfwidth`.
- Core numeric extraction, calibration, shock propagation, and portfolio math remain 100% deterministic (`< 2.5s` live shock SLA with or without `GEMINI_API_KEY`).

## Review Focus

1. **Mutated/injected documents on live shock re-runs:** Calling `apply_shock()` repeatedly must deep-copy base docs so sanitization never mutates base state in-place across consecutive judge tests. (Pinned in `tests/test_api_and_shocks.py::test_repeated_shocks_do_not_mutate_base_docs`.)
2. **Decimal & Indian unit splitting (`₹1,284.6 crore`, `10.0%`, `45 bps`):** Sentence segmentation must never split on decimal points inside numbers. (Pinned in `tests/test_custody.py::test_decimal_numbers_and_inr_units_stay_intact`.)
3. **Echo-cascade vs. truly independent newsrooms:** 12 paraphrased social posts from one burst collapse to `N_eff == 1` (`QUARANTINED_ECHO_CASCADE`), whereas distinct filings/newsrooms stay independent (`N_eff >= 2`). (Pinned in `tests/test_cascade.py::test_echo_storm_collapses_while_independent_sources_stay_distinct`.)
4. **Macro shock differentiation across sectors:** An RBI repo rate hike (`+25/+50 bps`) must shift rate-sensitive sectors (`NBFC`, `Banks`, `Auto`) differently from defensive/export sectors (`IT`, `Pharma`) and visibly move `Flip Boundary` / `p_final`. (Pinned in `tests/test_calibrator.py::test_rbi_macro_shock_differentiates_sectors`.)
5. **Conformal / DECLINED zeroing & Sharpe solver infeasibility guard:** When many tickers are `DECLINED`, or trailing drawdown exceeds `drawdown_break`, `optimize_portfolio` must return feasible weights summing `<= 1 - cash_min` with zero `NaN`s and `w_i == 0` for all `DECLINED` calls. (Pinned in `tests/test_debate_portfolio.py::test_declined_calls_forced_to_zero_and_drawdown_breaker_applies`.)

---

### Task 1: Environment Setup, Config & `.gitignore`

**Files:**
- Create: `.gitignore`, `requirements.txt`, `epidoxa/__init__.py`, `epidoxa/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `SECTOR_RATE_BETAS: dict[str, float]`, `RISK_CAPS: dict`, `DISCLAIMER_TEXT: str`, `DEFAULT_SCHEMA_MAP: dict`

- [ ] **Step 1: Write `.gitignore` and `requirements.txt`** (include `notarisk/` in `.gitignore` alongside `__pycache__/`, `.pytest_cache/`, `.env`, `outputs/*.json`).
- [ ] **Step 2: Install missing runtime packages (`fastapi`, `uvicorn`, `pydantic`, `pytest`, `httpx`, `google-genai`) via `python -m pip install -r requirements.txt`**.
- [ ] **Step 3: Write failing test `tests/test_config.py::test_risk_caps_and_sector_betas_valid`** verifying caps (`single_max == 0.12`, `sector_max == 0.30`, `cash_min == 0.20`, `abstention_halfwidth == 0.15`) and presence of all 10 NSE sectors in `SECTOR_RATE_BETAS`.
- [ ] **Step 4: Run `python -m pytest tests/test_config.py -v`** (expect FAIL: `ModuleNotFoundError`).
- [ ] **Step 5: Implement `epidoxa/__init__.py` and `epidoxa/config.py`** and rerun `pytest` (expect PASS).

---

### Task 2: CaMeL Quarantine Firewall (`epidoxa/quarantine.py`)

**Files:**
- Create: `epidoxa/quarantine.py`
- Test: `tests/test_quarantine.py`

**Interfaces:**
- Consumes: `hashlib` / `epidoxa.custody.digest`
- Produces: `new_canary(run_id: str) -> str`, `scan(text: str) -> tuple[str, list[dict]]`, `severity(findings: list[dict]) -> int`, `envelope(text: str, canary: str) -> str`, `leaked(output: str, canary: str) -> bool`

- [ ] **Step 1: Write failing tests in `tests/test_quarantine.py`** checking zero-width stripping, Cyrillic homoglyph detection, prompt-injection override redaction, canary generation, envelope wrapping, and `leaked()` detection.
- [ ] **Step 2: Run `python -m pytest tests/test_quarantine.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/quarantine.py`** (porting and hardening `notarisk.sanitize` + markdown exfiltration / tool-override patterns).
- [ ] **Step 4: Run `python -m pytest tests/test_quarantine.py -v`** (expect PASS).

---

### Task 3: Cryptographic Custody Chain & Span Verifier (`epidoxa/custody.py`)

**Files:**
- Create: `epidoxa/custody.py`
- Test: `tests/test_custody.py`

**Interfaces:**
- Produces: `Doc`, `Claim`, `Ledger`, `norm_text(t: str) -> str`, `digest(*parts) -> str`, `parse_quantity(text: str)`, `sentence_spans(text: str) -> list[tuple[int, int]]`, `extract_claims(doc: Doc, simulate_noise: bool = False) -> list[Claim]`, `verify(claim: Claim, doc: Doc) -> Claim`

- [ ] **Step 1: Write failing tests in `tests/test_custody.py`** covering:
  - `test_decimal_numbers_and_inr_units_stay_intact` (`₹1,840.5 crore`, `12.4%`, `25 bps`, `1.42x`)
  - `test_claim_hash_tamper_returns_tampered`
  - `test_mismatched_number_fails_closed`
- [ ] **Step 2: Run `python -m pytest tests/test_custody.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/custody.py`** cleanly with polarity tagging (`+1` positive/ahead/cut, `-1` negative/behind/hike/fraud, `0` neutral).
- [ ] **Step 4: Run `python -m pytest tests/test_custody.py -v`** (expect PASS).

---

### Task 4: Echo-Cascade Graph Collapse (`epidoxa/cascade.py`)

**Files:**
- Create: `epidoxa/cascade.py`
- Test: `tests/test_cascade.py`

**Interfaces:**
- Consumes: `epidoxa.custody.Doc`
- Produces: `Cluster`, `Cascade`, `shingles(text: str, k: int = 5) -> set[tuple]`, `simhash(text: str, bits: int = 64) -> int`, `collapse(docs: list[Doc], jac_threshold: float = 0.45, ham_threshold: int = 10) -> Cascade`

- [ ] **Step 1: Write failing tests in `tests/test_cascade.py`** covering `test_echo_storm_collapses_while_independent_sources_stay_distinct` (13 paraphrased A17 posts -> `n_eff == 1`, `echo_ratio == 13.0`, `verdict() == "QUARANTINED_ECHO_CASCADE"`; 3 distinct docs -> `n_eff == 3`, `"CORROBORATED"`).
- [ ] **Step 2: Run `python -m pytest tests/test_cascade.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/cascade.py`** using 64-bit BLAKE2b SimHash, 5-shingle Jaccard, Union-Find, and `networkx` cascade graph edge list export for UI inspection.
- [ ] **Step 4: Run `python -m pytest tests/test_cascade.py -v`** (expect PASS).

---

### Task 5: Multi-Format Dataset Ingestion, 36-Week Synthetic Time Machine & SQLite FTS5 Index (`epidoxa/ingest.py`)

**Files:**
- Create: `epidoxa/ingest.py`, `config/dataset_schema.json`
- Test: `tests/test_ingest.py`

**Interfaces:**
- Consumes: `epidoxa.custody.Doc`, `epidoxa.config.SECTOR_RATE_BETAS`, `epidoxa.config.DEFAULT_SCHEMA_MAP`
- Produces: `MarketDataset`, `build_synthetic_market(seed: int = 7, n_companies: int = 50, n_weeks: int = 36) -> MarketDataset`, `load_market_from_dir(data_dir: str, schema_path: str | None = None) -> MarketDataset`, `shock_doc(...) -> Doc`, `DocumentIndex` (SQLite `:memory:` FTS5 BM25 table)

- [ ] **Step 1: Write failing tests in `tests/test_ingest.py`** checking 50 companies × 36 weeks panel shape, presence of `A17` echo storm + poisoned doc + RBI macro doc, FTS5 BM25 search returning relevant snippets, and CSV/JSON directory loading round-trip.
- [ ] **Step 2: Run `python -m pytest tests/test_ingest.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/ingest.py` and `config/dataset_schema.json`**.
- [ ] **Step 4: Run `python -m pytest tests/test_ingest.py -v`** (expect PASS).

---

### Task 6: Walk-Forward Platt Calibrator, Macro×Sector Propagation & Conformal Band (`epidoxa/calibrator.py`)

**Files:**
- Create: `epidoxa/calibrator.py`
- Test: `tests/test_calibrator.py`

**Interfaces:**
- Consumes: `MarketDataset`, `Claim`, `Cascade`, `SECTOR_RATE_BETAS`, `RISK_CAPS`
- Produces: `CalibrationResult`, `CalibratedPrediction`, `train_and_calibrate(dataset: MarketDataset) -> CalibrationResult`, `score_company(...) -> CalibratedPrediction`

- [ ] **Step 1: Write failing tests in `tests/test_calibrator.py`** checking:
  - Out-of-fold `brier_calibrated <= brier_uncalibrated` on 36-week `TimeSeriesSplit(n_splits=5)`
  - `test_rbi_macro_shock_differentiates_sectors` (e.g., `+50 bps` lowers `NBFC` probability while supporting/holding `IT`)
  - High `echo_ratio` widens `conformal_halfwidth` while bounding `abs(delta_reflexive) <= 0.05`
  - `DECLINED` status sets `p_final == base_rate`
- [ ] **Step 2: Run `python -m pytest tests/test_calibrator.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/calibrator.py`** using `sklearn.model_selection.TimeSeriesSplit`, `LogisticRegression`, `CalibratedClassifierCV(method="sigmoid")`, `brier_score_loss`, and rolling conformal quantiles.
- [ ] **Step 4: Run `python -m pytest tests/test_calibrator.py -v`** (expect PASS).

---

### Task 7: 3-Counsel + Judge Debate, Minimum Flip Boundary, Gemini 4 Adapter & SciPy Portfolio (`epidoxa/debate.py`, `epidoxa/portfolio.py`)

**Files:**
- Create: `epidoxa/debate.py`, `epidoxa/portfolio.py`
- Test: `tests/test_debate_portfolio.py`

**Interfaces:**
- Produces:
  - `debate.run_debate(...) -> DebateOutput` (strictly wraps any untrusted context in `quarantine.envelope(..., canary)` and verifies `not leaked(...)`; supports `google-genai` when `GEMINI_API_KEY` exists + deterministic offline fallback)
  - `debate.compute_flip_boundary(...) -> dict`
  - `portfolio.optimize_portfolio(...) -> dict` (`SLSQP` maximizing Sharpe under `single_max`, `sector_max`, `cash_min`, `DECLINED` zeroing, `drawdown_break`, computing Sharpe, MDD, and `weight_diff`)

- [ ] **Step 1: Write failing tests in `tests/test_debate_portfolio.py`** verifying 3 Counsels + Judge output, zero uncited claims, non-empty `flip_boundary`, Hinglish text, and `test_declined_calls_forced_to_zero_and_drawdown_breaker_applies`.
- [ ] **Step 2: Run `python -m pytest tests/test_debate_portfolio.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/debate.py` and `epidoxa/portfolio.py`**.
- [ ] **Step 4: Run `python -m pytest tests/test_debate_portfolio.py -v`** (expect PASS).

---

### Task 8: End-to-End Pipeline, Decision DNA, FastAPI Server & Submission Exporter (`epidoxa/pipeline.py`, `epidoxa/api.py`, `scripts/export_submission.py`)

**Files:**
- Create: `epidoxa/pipeline.py`, `epidoxa/api.py`, `scripts/export_submission.py`
- Test: `tests/test_api_and_shocks.py`

**Interfaces:**
- Produces: `EngineState`, `run_pipeline(...)`, `apply_shock(...)`, `export_outputs(...)`, FastAPI `app`

- [ ] **Step 1: Write failing tests in `tests/test_api_and_shocks.py`** using `fastapi.testclient.TestClient` testing `/api/health`, `/api/state`, `/api/company/A17`, `rbi_hike` shock (`Δp != 0`), `fake_fraud` shock (`p_fundamental` unchanged, `conformal_halfwidth` widened or `Δp == 0`), `poisoned` shock (`quarantine` incremented, `Δp == 0`, `canary_leaks == 0`), `< 2.5s` runtime, and `test_repeated_shocks_do_not_mutate_base_docs`.
- [ ] **Step 2: Run `python -m pytest tests/test_api_and_shocks.py -v`** (expect FAIL).
- [ ] **Step 3: Implement `epidoxa/pipeline.py`, `epidoxa/api.py`, and `scripts/export_submission.py`**.
- [ ] **Step 4: Run full backend test suite `python -m pytest tests/ -v`** (expect 100% PASS).

---

### Task 9: Operate-Mode Operator Console UI (`web/`) & Playwright Chromium QA (`tests/verify_browser.py`)

**Files:**
- Create: `web/index.html`, `web/styles.css`, `web/app.js`, `tests/verify_browser.py`

- [ ] **Step 1: Build `web/index.html`, `web/styles.css`, `web/app.js`** adhering to `impeccable` (`operate.md` + `craft-floor.md`), `design-taste-frontend`, `animate`, and `modern-web-guidance-plugin`: restrained ink/paper palette, tabular numerals, inline SVG icons, live Company Inspector (Custody Receipt tamper tester, Cascade Graph collapse metrics, 3-Counsel + Judge Debate, Minimum Flip Boundary, Plain/Hinglish + Web Speech audio toggle), **Live Market Shock Injector**, Decision DNA diff table, Portfolio Allocation & Limit Receipts, and explicit Guardrails footer.
- [ ] **Step 2: Run `impeccable` audit / `tests/verify_browser.py` with Playwright Chromium** against live `uvicorn` server at `1440x900` and `390x844`: verify zero console errors, test clicking A17 + injecting all 3 shocks + toggling Hinglish, and capture submission screenshots to `docs/screenshots/`.

---

### Task 10: Documentation, Cloud Deployment Config & Submission Packaging

**Files:**
- Create: `Dockerfile`, `README.md`, `scripts/cloud_deploy_check.py`

- [ ] **Step 1: Write `Dockerfile` (single-container Cloud Run / portable host) and `README.md`** using `academic-writing-and-docs` standards: architecture diagram, verified metrics from actual run, setup/commands, model/stack disclosures, AI assistant disclosure, and risk disclaimers.
- [ ] **Step 2: Run `python scripts/export_submission.py`** to generate `outputs/forecasts.json` and `outputs/portfolio.json`, run `python -m pytest tests/ -v`, and run `python tests/verify_browser.py`.
- [ ] **Step 3: Verify git repository state cleanly** (`git init`, clean `.gitignore`, ready to push separate non-forked GitHub repos for Hack2Skill + Devfolio).
