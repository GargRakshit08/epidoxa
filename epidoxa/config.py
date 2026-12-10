"""Shared configuration, NSE sector macro sensitivities, risk caps, and guardrails."""

from __future__ import annotations

PRODUCT_NAME = "EPIDOXA"
EXTRACTOR_VERSION = "epx-1.0"
PAPER_CAPITAL_INR = 1_000_000  # ₹10,00,000 simulated paper portfolio

# Sensitivity of 4-week relative excess return to a +25 bps RBI repo rate surprise.
SECTOR_RATE_BETAS: dict[str, float] = {
    "NBFC": -0.60,
    "Auto": -0.45,
    "Metals": -0.35,
    "Cement": -0.30,
    "Banks": -0.25,
    "Chemicals": -0.15,
    "Energy": -0.10,
    "FMCG": 0.05,
    "Pharma": 0.15,
    "IT": 0.25,
}

SECTOR_FULL_NAMES: dict[str, str] = {
    "NBFC": "NBFC & Consumer Lending",
    "Auto": "Automobiles & EV Components",
    "Metals": "Metals & Mining",
    "Cement": "Cement & Infrastructure",
    "Banks": "Private & PSU Banking",
    "Chemicals": "Specialty Chemicals",
    "Energy": "Energy & Power Utilities",
    "FMCG": "Consumer Staples (FMCG)",
    "Pharma": "Pharmaceuticals & Healthcare",
    "IT": "IT Services & Software",
}

RISK_CAPS: dict[str, float] = {
    "single_max": 0.12,
    "sector_max": 0.30,
    "cash_min": 0.20,
    "drawdown_break": 0.12,
    "abstention_halfwidth": 0.15,
    "min_strength": 0.70,
    "min_edge": 0.04,
}

DISCLAIMER_TEXT = (
    "Research & Education Only — Paper Trading Simulation (₹10,00,000 virtual capital). "
    "EPIDOXA does not provide SEBI-registered investment advice, brokerage execution, or guaranteed returns. "
    "Company codes (A01–A50), dates, and prices remain anonymised per PromptWaves Rule 4.1."
)

DEFAULT_SCHEMA_MAP: dict[str, dict[str, str]] = {
    "prices": {
        "company": "company",
        "week_idx": "week_idx",
        "close": "close",
        "benchmark_close": "benchmark_close",
        "volume": "volume",
    },
    "documents": {
        "id": "id",
        "kind": "kind",
        "source": "source",
        "domain": "domain",
        "ts": "ts",
        "text": "text",
        "company": "company",
        "trust": "trust",
    },
    "companies": {
        "sector": "sector",
        "hist": "hist",
    },
}
