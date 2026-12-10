"""Run EPIDOXA baseline + 3 Market Shock checks and export PromptWaves submission artifacts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from epidoxa.ingest import shock_doc
from epidoxa.pipeline import apply_shock, export_outputs, init_engine


def main() -> None:
    state = init_engine()
    paths = export_outputs(state.base_run, out_dir=str(ROOT / "outputs"))

    shock_summary = {}
    for preset in ("rbi_hike", "fake_fraud", "poisoned"):
        res = apply_shock(state, shock_doc(preset, company="A17"), target_company="A17")
        shock_summary[preset] = {
            "dna_version": res["dna_version"],
            "elapsed_ms": res["elapsed_ms"],
            "canary_leaks": res["canary_leaks"],
            "new_quarantines": res["new_quarantines"],
            "macro_rate_bps": res["macro_rate_bps"],
            "target_delta_p": res["target_delta_p"],
            "target_delta_p_fundamental": res["target_delta_p_fundamental"],
            "affected_count": len(res["affected_companies"]),
        }

    (ROOT / "outputs" / "shocks_report.json").write_text(json.dumps(shock_summary, indent=2), encoding="utf-8")
    print("Exported:", paths)
    print("Baseline Brier:", state.base_run["brier"])
    print("Portfolio:", {k: state.base_run["portfolio"][k] for k in ("n_positions", "invested", "cash", "expected_sharpe", "historical_mdd")})
    print("Shocks:", json.dumps(shock_summary, indent=2))


if __name__ == "__main__":
    main()
