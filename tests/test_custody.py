from epidoxa.custody import Claim, Doc, Ledger, extract_claims, parse_quantity, sentence_spans, verify


def test_decimal_numbers_and_inr_units_stay_intact():
    text = (
        "Quarterly filing for A17. Revenue for Q2 came in at ₹1,840.5 crore. "
        "EBITDA margin stood at 19.0%. Repo rate rose by 25 bps. Net debt was 1.42x."
    )
    spans = sentence_spans(text)
    sentences = [text[s:e].strip() for s, e in spans]
    assert any("₹1,840.5 crore." in s for s in sentences)
    assert any("19.0%." in s for s in sentences)
    assert parse_quantity("₹1,840.5 crore") == (1840.5 * 1e7, "inr")
    assert parse_quantity("19.0%") == (19.0, "pct")
    assert parse_quantity("25 bps") == (25.0, "bps")
    assert parse_quantity("1.42x") == (1.42, "multiple")


def test_claim_hash_tamper_returns_tampered():
    doc = Doc(
        id="F17-A17",
        kind="filing",
        source="nse-filing",
        domain="nseindia.example",
        ts="2026-11-04T09:15:00",
        text="Revenue growth was 12.0% year on year. EBITDA margin stood at 19.0%.",
        company="A17",
        trust="trusted_filing",
    )
    claims = extract_claims(doc)
    assert len(claims) == 2
    verified = [verify(c, doc) for c in claims]
    assert all(c.ok and c.status == "VERIFIED" for c in verified)
    assert len(verified[0].ch) == 32

    mutated = Doc(
        id=doc.id,
        kind=doc.kind,
        source=doc.source,
        domain=doc.domain,
        ts=doc.ts,
        text=doc.text + " amended.",
        company=doc.company,
        trust=doc.trust,
    )
    recheck = verify(Claim(**verified[0].__dict__), mutated)
    assert recheck.status == "TAMPERED"
    assert not recheck.ok


def test_mismatched_number_fails_closed():
    doc = Doc(
        id="F01-A01",
        kind="filing",
        source="nse-filing",
        domain="nseindia.example",
        ts="2026-11-04T09:15:00",
        text="Revenue growth was 12.0% year on year.",
        company="A01",
        trust="trusted_filing",
    )
    claim = extract_claims(doc)[0]
    bad = Claim(**{**claim.__dict__, "value": 120.0})
    checked = verify(bad, doc)
    assert checked.status == "MISMATCH"
    assert not checked.ok

    ledger = Ledger(claims=[checked])
    assert ledger.verified("A01") == []
    assert ledger.tally()["MISMATCH"] == 1
