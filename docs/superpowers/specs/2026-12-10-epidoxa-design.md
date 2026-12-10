# EPIDOXA — Finalized Design Specification

**Date:** 2026-12-10  
**Project Name:** **EPIDOXA** (*Episteme* [notarised evidence] vs. *Doxa* [reflexive crowd belief])  
**Target Event:** PromptWaves by jsmyn.labs (`PromptWaves Participant Handbook.pdf`)  
**Submission Cutoff:** 10 Dec 2026, 10:00 PM IST (Round 2 Devfolio) + Round 1 Hack2Skill  

---

## 1. Core Thesis & Differentiation

EPIDOXA combines three verifiable primitives into a single fail-closed research instrument:
1. **Cryptographic Custody Chain (ported & upgraded from `notarisk`):** Every extracted claim computes `claim_hash = SHA256(doc_hash, span, quote, anchor, extractor_version)[:32]` and must re-derive its exact character span, numeric anchor, and normalized unit against live source text (`VERIFIED | MISMATCH | TAMPERED | UNVERIFIABLE`). Anything else fails closed and is dropped before debate.
2. **Echo-Cascade Graph Collapse ($N_{\text{eff}}$):** Rather than counting raw posts, 5-word-shingle Jaccard + 64-bit BLAKE2b SimHash + temporal burstiness union-find collapses paraphrased astroturfing bursts into origin cascades (`N_eff` and `echo_ratio = N_raw / N_eff`). Uncorroborated `social` items (`N_eff < 2`) **cannot** enter `p_fundamental`—they only feed bounded `Delta_reflexive` (capped at `±0.05`) and widen uncertainty.
3. **CaMeL Data/Control Quarantine with Canary Envelope:** Untrusted feed text never touches Debate/Judge or numeric models directly. Deterministic detectors strip zero-width chars, Cyrillic homoglyphs, instruction overrides, forged role markers, canary exfiltration, guaranteed-return promises, and payment CTAs. Redacted text enters LLM/Debate only inside a `CANARY-<digest>` envelope; any canary leak fails the run. Poisoned documents (`injection_detected=True`) fail closed with `Δp = 0`.
4. **Walk-Forward Calibration + Conformal Abstention + Declined Calls Ledger:** Historical `(ticker, t)` panels train a leakage-free `TimeSeriesSplit(5)` Platt-calibrated model (`CalibratedClassifierCV` over `LogisticRegression`) on price/volume/volatility/momentum, sector-interacted RBI macro rate regime (`macro_rate_delta * sector_rate_beta`), and corroborated filing signals, minimizing **Brier Score**. An **Adaptive Conformal Half-Width** (`conformal_halfwidth`) widens under contradiction or echo storms. Calls with insufficient strength, high conformal uncertainty (`conformal_halfwidth > 0.15`), or insufficient edge over `base_rate` are explicitly **DECLINED** (`p_final = base_rate`, `w_i = 0.0`).
5. **Adversarial Debate + Minimum Flip Boundary + Constrained Portfolio:** 3 Counsels (**Bull Evidence Investigator**, **Forensic Bear/Falsifier** using SQLite FTS5 BM25 contradiction search, **Market Flow & Crowd Counsel**) debate over span-verified claims, synthesized by an **Adversarial Judge & Citation Auditor**. A **Minimum Flip Boundary** solver computes the exact filing/macro delta required to overturn each call. A deterministic `scipy.optimize.minimize(..., method="SLSQP")` controller maximizes Sharpe subject to single-name cap (`<= 0.12`), sector cap (`<= 0.30`), cash floor (`>= 0.20`), conformal/declined zeroing, and drawdown circuit breaker (`MDD <= 0.12`).

---

## 2. Settled Engineering Decisions (From Builder Review)

1. **Codebase Unification:** Build cleanly in `epidoxa/` + `web/` + `tests/` inside `d:\STOCK MARKET`; exclude `notarisk/` via `.gitignore` so the submitted repository is 100% cohesive **EPIDOXA** without duplicate packages.
2. **Dataset Flexibility:** Provide `epidoxa/ingest.py` supporting both (a) real organiser CSV/JSON/TXT datasets mapped via `config/dataset_schema.json` (or uploaded live in the UI/API) and (b) an expanded deterministic 50-company (`A01..A50`), 36-week historical NSE Time Machine generator with full weekly price/benchmark series, quarterly filings, transcripts, broker news, a 13-post A17 echo storm, a poisoned document, and RBI macro events—so `TimeSeriesSplit` trains on authentic multi-period history immediately.
3. **Quarantine & Source-Tier Boundary (Fail Closed):** Any document where `sanitize.scan()` detects injection (`severity > 0`) is hard-quarantined (`quarantined=True`) and excluded from claim extraction, $N_{\text{eff}}$, `p_fundamental`, and portfolio optimization (`Δp = 0`). Uncorroborated `social` items (`N_eff < 2`) never modify `p_fundamental`; they only adjust bounded `Delta_reflexive` (within `[-0.05, +0.05]`) and inflate `conformal_halfwidth`.
4. **LLM Role & Latency SLA (`< 2.5s` Live Shock):** Core extraction, custody hashing, SimHash collapse, Platt calibration, RBI macro×sector propagation, and `SLSQP` portfolio optimization execute 100% deterministically in `< 500ms` (zero API dependency). When `GEMINI_API_KEY` is present, `google-genai >= 3.5.0` (`gemini-3.5-flash-lite` / `gemini-4-hydrogen`) enriches selected ticker Debate synthesis and Hindi/Hinglish plain-language explanations strictly inside the `CANARY` envelope with disk caching; when absent, deterministic templates guarantee identical numeric accuracy, Brier calibration, and portfolio weights.
5. **Declined / Abstention Behavior:** Triggering `abstention_flag` (`conformal_halfwidth > 0.15` or `evidence_strength < 0.70` or `|p_final - base_rate| < 0.08`) marks the call `DECLINED`, sets `p_final = base_rate` (Brier-optimal), and enforces `w_i = 0.0` in the portfolio solver (flowing into cash).

---

## 3. Architecture & Endpoints

- **Backend (`epidoxa/`):** `config.py`, `quarantine.py`, `custody.py`, `cascade.py`, `ingest.py`, `calibrator.py`, `debate.py`, `portfolio.py`, `pipeline.py`, `api.py`
- **API Endpoints (`FastAPI` + `uvicorn` on port `8000`):**
  - `GET /api/health` — status, dataset mode, Gemini availability, latency metrics
  - `GET /api/state` — market summary, quarantine log, custody tally, cascades, Brier comparison, all 50 calls (CALLED + DECLINED), portfolio weights & limit receipts, Decision DNA history
  - `GET /api/company/{code}` — full company dossier: verified/rejected claims with custody hashes, cascade clusters, 3-Counsel + Judge debate, Flip Boundary, Plain-English + Hinglish explanation
  - `POST /api/shock` — Rule 4.1 live judge feed injection (`preset`: `"rbi_hike" | "fake_fraud" | "poisoned" | "custom"`, plus arbitrary `company`, `kind`, `trust`, `text`), returning before/after Decision DNA diff, `Δp`, quarantine diff, portfolio diff, and canary status
  - `POST /api/dataset/upload` — live upload/reload of organiser CSV/JSON files via schema mapper
  - `GET /api/export` — exports `outputs/forecasts.json` and `outputs/portfolio.json`
- **Frontend (`web/`):** Single-page **Operate-mode** research workstation served by FastAPI (`index.html`, `styles.css`, `app.js`):
  - Portfolio & Calibration Overview strip (Brier vs raw baseline, Sharpe, Max Drawdown, Cash %, Quarantine count, Custody verification rate)
  - Company Inspector (search/filter CALLED vs DECLINED, tabular probabilities + conformal bands, **3-Counsel + Judge Debate**, **Custody Receipt Verifier** with live tamper-test button, **Minimum Flip Boundary**, **Plain / Hinglish** toggle + browser Web Speech voice readout)
  - **Live Market Shock Console** (one-click RBI Rate Hike, Fake Fraud Rumour, Poisoned Prompt Injection, or Custom Judge Text, showing instant `Δp`, Decision DNA v1→v2 diff, and Portfolio Weight diff)
  - Explicit **Education / Research Only · Paper Trading Only** risk disclosure footer.
