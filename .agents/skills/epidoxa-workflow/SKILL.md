---
name: epidoxa-workflow
description: >-
  End-to-end engineering, verification, UI audit, browser QA, and submission workflow
  for EPIDOXA on PromptWaves, orchestrating all relevant Antigravity skills and plugins.
---

# EPIDOXA Multi-Skill & Plugin Build Workflow

Use this workspace skill whenever building, testing, auditing, documenting, or deploying **EPIDOXA**.

## Stage-to-Skill & Plugin Matrix

| Stage | Skills & Plugins Activated | Concrete Output / Gate |
|---|---|---|
| 1. Spec & Planning | `brainstorming`, `writing-plans`, `spec-driven-execution`, `agy-customizations` | [Design Spec](../../../docs/superpowers/specs/2026-12-10-epidoxa-design.md), [TDD Plan](../../../docs/superpowers/plans/2026-12-10-epidoxa-plan.md), `AGENTS.md` |
| 2. Parallel Core Build | `run-workflow`, `dispatching-parallel-agents`, `test-driven-development` | Parallel implementation across Quant/Calibrator, Forensics/Custody, Debate/API, and Operator Console |
| 3. LLM & Hinglish Enrichment | `gemini-api` (`gemini-api-dev`, `google-genai >= 3.5.0`) | Optional `gemini-3.5-flash-lite` / `gemini-4-hydrogen` debate & Hindi/Hinglish prose inside `CANARY` envelope + zero-key fallback |
| 4. Operator Console UI | `design-taste-frontend`, `impeccable`, `animate`, `motion-libraries`, `modern-web-guidance-plugin` | Restrained Operate-mode `web/` console, tabular metrics, native `<dialog>`, 150-200ms state transitions, `impeccable` check |
| 5. End-to-End QA & Shocks | `systematic-debugging`, `verification-before-completion`, `webapp-testing`, `chrome-devtools-plugin`, `smoke-test` | Passing `pytest` suite + Playwright headless verification of 3 live Market Shocks + screenshots in `docs/screenshots/` |
| 6. Submission & Packaging | `academic-writing-and-docs`, `gslides`, `gdocs`, `gsheets` | `README.md`, `outputs/forecasts.json`, `outputs/portfolio.json`, optional Google Slides deck & Sheets calibration audit |
| 7. Deployment | `google-cloud-developer` (`gcloud` Cloud Run) / `cloudflare` (`cf-cli`) / `vercel-plugin` / `netlify` | Single-container `Dockerfile` + deploy scripts ready for public Devfolio URL |

## Execution Checklist

1. Run `python -m pytest tests/ -v` — verify 100% pass with 0 skipped tests.
2. Run `python scripts/export_submission.py` — generate `outputs/forecasts.json` and `outputs/portfolio.json`.
3. Run `python tests/verify_browser.py` — verify rendered DOM, zero console/page errors, live shock injection (`rbi_hike`, `fake_fraud`, `poisoned`), and save screenshots to `docs/screenshots/`.
4. Verify `README.md` contains architecture diagram, live Brier/Sharpe/custody metrics, model/stack list, AI assistant disclosure, and risk disclaimers.
