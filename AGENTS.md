# EPIDOXA Workspace Rules

These rules apply to all agents working in `d:\STOCK MARKET`.

## 1. Product & Hackathon Compliance (PromptWaves)
- **Project Identity:** Build and present **EPIDOXA** (*Episteme vs. Doxa*). Never leave duplicate or conflicting prototypes in deliverable paths; keep `notarisk/` ignored in `.gitignore`.
- **No De-Anonymisation & No External Market Data:** Only process the provided dataset (or `epidoxa/ingest.py` synthetic fixture). Never call external stock/news APIs or attempt to identify anonymised `A01..A50` companies.
- **Guardrails (Requirement 08):** Every forecast, API response, README, and UI view must clearly state: research & education only, paper trading only, no guaranteed returns.
- **Disclosures:** `README.md` must explicitly disclose all models/stacks used and that AI coding assistants were used.

## 2. Architectural Invariants (Never Violate)
- **Fail-Closed Quarantine (CaMeL Boundary):** Any document flagged by `epidoxa.quarantine.scan()` (`findings` non-empty) must be excluded from claim extraction, $N_{\text{eff}}$, `p_fundamental`, and portfolio optimization (`Δp = 0`). Untrusted text reaching any LLM must be wrapped in `envelope(text, canary)` and checked via `leaked(output, canary)`.
- **Fail-Closed Custody Verification:** Every extracted claim must carry `claim_hash` and pass `custody.verify()` against the live document text (`VERIFIED`). Rejected claims (`MISMATCH`, `TAMPERED`, `UNVERIFIABLE`) are logged and never passed into debate or calibration.
- **Deterministic Quantitative Path:** LLMs never compute probabilities, Brier scores, Sharpe ratios, drawdowns, or portfolio weights. All numeric predictions (`calibrator.py`) and portfolio allocations (`portfolio.py`) run deterministically in Python (`scikit-learn`, `scipy`, `numpy`, `pandas`).
- **Source-Tier Gating:** Uncorroborated social claims (`N_eff < 2`) cannot alter `p_fundamental`; they only affect bounded `Delta_reflexive` (`[-0.05, +0.05]`) and widen `conformal_halfwidth`.

## 3. Windows Execution & Verification Standards
- **Python & Node:** Always use `python` (Python 3.13), never `python3`. Prefer `npm.cmd` / `npx.cmd` in PowerShell if invoking Node tools.
- **TDD & Verification Gate:** Write failing `pytest` assertions before production implementation (`test-driven-development`). Never claim completion without fresh verification output (`pytest`, API smoke checks, and headless Playwright Chromium verification with zero console errors).
- **UI Craft (`impeccable` Operate Mode):** High-contrast restrained palette, tabular numerals (`font-variant-numeric: tabular-nums`), real inline SVG icons, no decorative kickers/eyebrows, no gradient text, no fake metrics.
