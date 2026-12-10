from epidoxa.config import RISK_CAPS, SECTOR_RATE_BETAS, DISCLAIMER_TEXT, DEFAULT_SCHEMA_MAP


def test_risk_caps_and_sector_betas_valid():
    assert RISK_CAPS["single_max"] == 0.12
    assert RISK_CAPS["sector_max"] == 0.30
    assert RISK_CAPS["cash_min"] == 0.20
    assert RISK_CAPS["drawdown_break"] == 0.12
    assert RISK_CAPS["abstention_halfwidth"] == 0.15
    assert len(SECTOR_RATE_BETAS) >= 10
    assert SECTOR_RATE_BETAS["NBFC"] < 0
    assert SECTOR_RATE_BETAS["IT"] > 0
    assert "paper trading" in DISCLAIMER_TEXT.lower()
    assert "prices" in DEFAULT_SCHEMA_MAP
