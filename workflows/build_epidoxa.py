"""Dynamic multi-agent build & verification workflow for EPIDOXA.

Dependency-ordered DAG (zero cross-module import races) using Antigravity `run_workflow` primitives:
    ScriptPath="d:\\STOCK MARKET\\workflows\\build_epidoxa.py"
"""

root = WORKSPACES[0] if WORKSPACES else r"d:\STOCK MARKET"

phase("0 · Bootstrap, Git & Dependencies")
bootstrap = await agent(
    prompt=(
        f"In {root}, ensure .gitignore (excluding notarisk/), requirements.txt, "
        "epidoxa/__init__.py, epidoxa/config.py, and tests/test_config.py exist, "
        "Python deps are installed (`python -m pip install -r requirements.txt`), "
        "and `python -m pytest tests/test_config.py -v` passes."
    ),
    schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "summary": {"type": "string"}}, "required": ["ok", "summary"]},
    role="Bootstrap & Config Engineer",
)
log("Phase 0:", bootstrap)

phase("1 · Parallel Trust Core (Zero Mutual Dependencies)")
trust_slices = [
    {
        "role": "CaMeL Quarantine Firewall Agent",
        "task": (
            "Follow TDD for Task 2 in docs/superpowers/plans/2026-12-10-epidoxa-plan.md. "
            "Implement epidoxa/quarantine.py and tests/test_quarantine.py. "
            "Run `python -m pytest tests/test_quarantine.py -v` and confirm all pass."
        ),
    },
    {
        "role": "Cryptographic Custody Agent",
        "task": (
            "Follow TDD for Task 3 in docs/superpowers/plans/2026-12-10-epidoxa-plan.md. "
            "Implement epidoxa/custody.py and tests/test_custody.py. "
            "Run `python -m pytest tests/test_custody.py -v` and confirm all pass."
        ),
    },
    {
        "role": "Echo-Cascade Graph Agent",
        "task": (
            "Follow TDD for Task 4 in docs/superpowers/plans/2026-12-10-epidoxa-plan.md. "
            "Implement epidoxa/cascade.py (duck-typing .id, .text, .ts, .domain) and tests/test_cascade.py. "
            "Run `python -m pytest tests/test_cascade.py -v` and confirm all pass."
        ),
    },
]
trust_results = await parallel(
    trust_slices,
    lambda s: agent(
        prompt=s["task"],
        schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "tests": {"type": "string"}}, "required": ["ok", "tests"]},
        role=s["role"],
    ),
)
for res in trust_results:
    log("Phase 1:", res)

phase("2 · Dataset Ingestion & SQLite FTS5 Store")
ingest_res = await agent(
    prompt=(
        "Follow TDD for Task 5 in docs/superpowers/plans/2026-12-10-epidoxa-plan.md. "
        "Implement epidoxa/ingest.py, config/dataset_schema.json, and tests/test_ingest.py. "
        "Run `python -m pytest tests/test_ingest.py -v` and confirm all pass."
    ),
    schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "summary": {"type": "string"}}, "required": ["ok", "summary"]},
    role="Dataset & FTS5 Ingestion Engineer",
)
log("Phase 2:", ingest_res)

phase("3 · Parallel Quant Calibrator, Portfolio Solver & Operate Console UI")
quant_ui_slices = [
    {
        "role": "Walk-Forward Calibrator & Macro Agent",
        "task": (
            "Follow TDD for Task 6 in docs/superpowers/plans/2026-12-10-epidoxa-plan.md. "
            "Implement epidoxa/calibrator.py and tests/test_calibrator.py. "
            "Run `python -m pytest tests/test_calibrator.py -v` and confirm all pass."
        ),
    },
    {
        "role": "Debate, Gemini 4 & SciPy Portfolio Agent",
        "task": (
            "Follow TDD for Task 7 in docs/superpowers/plans/2026-12-10-epidoxa-plan.md. "
            "Implement epidoxa/debate.py (using google-genai >= 3.5.0 inside CANARY envelope with offline fallback), "
            "epidoxa/portfolio.py (SLSQP), and tests/test_debate_portfolio.py. "
            "Wait until epidoxa/calibrator.py exists if imported, or verify all tests pass with `python -m pytest tests/test_debate_portfolio.py -v`."
        ),
    },
    {
        "role": "Operate-Mode Console Frontend Agent",
        "task": (
            "Read C:\\Users\\Hp\\.gemini\\config\\skills\\impeccable\\reference\\operate.md and craft-floor.md. "
            "Implement Task 9 static frontend files web/index.html, web/styles.css, and web/app.js against the API contract in "
            "docs/superpowers/specs/2026-12-10-epidoxa-design.md."
        ),
    },
]
quant_ui_results = await parallel(
    quant_ui_slices,
    lambda s: agent(
        prompt=s["task"],
        schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "summary": {"type": "string"}}, "required": ["ok", "summary"]},
        role=s["role"],
    ),
)
for res in quant_ui_results:
    log("Phase 3:", res)

phase("4 · Pipeline Integration, FastAPI & Browser QA")
integration_res = await agent(
    prompt=(
        "Implement Task 8 (epidoxa/pipeline.py, epidoxa/api.py, scripts/export_submission.py, tests/test_api_and_shocks.py) "
        "and Task 9 browser verification (tests/verify_browser.py using Playwright Chromium at 1440x900 and 390x844). "
        "Run `python -m pytest tests/ -v` and `python tests/verify_browser.py` and report exact results."
    ),
    schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "summary": {"type": "string"}}, "required": ["ok", "summary"]},
    role="Integration & Playwright QA Lead",
)
log("Phase 4:", integration_res)

phase("5 · Release Packaging, Disclosures & Submission Export")
release_res = await agent(
    prompt=(
        "Implement Task 10: write Dockerfile, scripts/cloud_deploy_check.py, and README.md. "
        "Run `python scripts/export_submission.py`, `python -m pytest tests/ -v`, and `python tests/verify_browser.py` "
        "and report verified metrics, test counts, and screenshot paths."
    ),
    schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "report": {"type": "string"}}, "required": ["ok", "report"]},
    role="Submission & Compliance Auditor",
)
log("Phase 5:", release_res)
