"""Cryptographic custody chain, fail-closed span verification, and unit parsing."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

from .config import EXTRACTOR_VERSION

_METRIC_PATTERNS: list[tuple[str, str]] = [
    ("net debt", "net_debt"),
    ("order book", "order_book"),
    ("volume growth", "volume"),
    ("revenue growth", "growth"),
    ("ebitda margin", "margin"),
    ("margin", "margin"),
    ("guidance", "guidance"),
    ("revenue", "revenue"),
    ("profit", "profit"),
    ("repo rate", "repo_rate"),
    ("inflation", "inflation"),
    ("fraud", "fraud_allegation"),
]

_NUM_RE = re.compile(
    r"(₹\s*)?(?<![A-Za-z#])([0-9][0-9,]*(?:\.[0-9]+)?)\s*"
    r"(%|bps|x|crores?|cr|lakhs?|lacs?|millions?|mn|billions?|bn|thousand)?",
    re.I,
)

_SCALE: dict[str, float] = {
    "crore": 1e7,
    "crores": 1e7,
    "cr": 1e7,
    "lakh": 1e5,
    "lakhs": 1e5,
    "lac": 1e5,
    "lacs": 1e5,
    "million": 1e6,
    "millions": 1e6,
    "mn": 1e6,
    "billion": 1e9,
    "billions": 1e9,
    "bn": 1e9,
    "thousand": 1e3,
}

_POSITIVE_WORDS = ("grew", "rose", "expanded", "ahead", "cut", "upgraded", "beat", "strong", "raised guidance")
_NEGATIVE_WORDS = ("fell", "declined", "behind", "contracted", "fraud", "resigned", "probe", "downgraded", "raised")


def norm_text(text: str) -> str:
    """Canonical NFKC + single-whitespace representation used across all hashes."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "")).strip()


def digest(*parts: object) -> str:
    """Return 32-char SHA-256 hex digest over pipe-joined fields."""
    payload = "|".join(str(p) for p in parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:32]


def _g6(v: float) -> float:
    return float(f"{v:.6g}")


def parse_quantity(text: str) -> tuple[float, str] | None:
    """Extract the first numeric quantity and normalized unit from Indian/global market idioms."""
    match = _NUM_RE.search(text or "")
    if not match:
        return None
    try:
        val = float(match.group(2).replace(",", ""))
    except ValueError:
        return None
    unit = (match.group(3) or "").lower()
    if unit == "%":
        return (val, "pct")
    if unit == "bps":
        return (val, "bps")
    if unit == "x":
        return (val, "multiple")
    if unit in _SCALE:
        return (val * _SCALE[unit], "inr")
    return (val, "num")


def canon(qty: tuple[float, str] | None) -> tuple[str, float] | None:
    if qty is None:
        return None
    val, unit = qty
    return (unit, _g6(val))


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Split text into sentence character spans without breaking inside decimal numbers."""
    spans: list[tuple[int, int]] = []
    start = 0
    for idx, ch in enumerate(text):
        if ch not in ".!?":
            continue
        prev_c = text[idx - 1] if idx > 0 else ""
        next_c = text[idx + 1] if idx + 1 < len(text) else ""
        if ch == "." and prev_c.isdigit() and next_c.isdigit():
            continue
        spans.append((start, idx + 1))
        start = idx + 1
    if start < len(text):
        spans.append((start, len(text)))
    return spans


@dataclass
class Doc:
    id: str
    kind: str  # filing | transcript | news | social | macro
    source: str
    domain: str
    ts: str
    text: str
    company: str = ""
    trust: str = "untrusted"  # trusted_filing | rss | social
    week_idx: int = 0
    spoofed_value: float | None = None

    @property
    def dh(self) -> str:
        """Notarised SHA-256 document hash over normalized live text."""
        return digest("doc", self.id, norm_text(self.text))


@dataclass
class Claim:
    id: str
    doc_id: str
    company: str
    metric: str
    value: float
    unit: str
    start: int
    end: int
    quote: str
    anchor: str
    doc_hash: str
    polarity: int = 0
    status: str = "UNVERIFIABLE"
    note: str = ""

    @property
    def ch(self) -> str:
        """Custody hash binding document hash, exact character span, quote, and anchor."""
        return digest(
            "claim",
            self.doc_hash,
            self.start,
            self.end,
            norm_text(self.quote),
            self.anchor,
            EXTRACTOR_VERSION,
        )

    @property
    def ok(self) -> bool:
        return self.status == "VERIFIED"


def verify(claim: Claim, doc: Doc) -> Claim:
    """Fail-closed span verification; detects document tampering, offset drift, and numeric mismatch."""
    if claim.doc_hash != doc.dh:
        claim.status = "TAMPERED"
        claim.note = "live document no longer matches notarised doc_hash"
        return claim

    if claim.start < 0 or claim.end > len(doc.text) or claim.start >= claim.end:
        claim.status = "UNVERIFIABLE"
        claim.note = "character span out of bounds"
        return claim

    live_span = doc.text[claim.start : claim.end]
    if norm_text(live_span) != norm_text(claim.quote):
        claim.status = "MISMATCH"
        claim.note = "span text does not match quoted passage"
        return claim

    if claim.anchor and norm_text(claim.anchor) not in norm_text(live_span):
        claim.status = "MISMATCH"
        claim.note = "numeric anchor absent from cited passage"
        return claim

    if claim.anchor and canon(parse_quantity(claim.anchor)) != canon((claim.value, claim.unit)):
        claim.status = "MISMATCH"
        claim.note = f"claimed {claim.value:g} {claim.unit} but span reads {canon(parse_quantity(claim.anchor))}"
        return claim

    claim.status = "VERIFIED"
    claim.note = "custody verified"
    return claim


def _infer_polarity(sentence: str, metric: str) -> int:
    low = sentence.lower()
    if metric == "repo_rate":
        if "cut" in low or "lowered" in low:
            return 1
        if "raised" in low or "hike" in low:
            return -1
    if any(w in low for w in _NEGATIVE_WORDS):
        return -1
    if any(w in low for w in _POSITIVE_WORDS):
        return 1
    return 0


def extract_claims(doc: Doc, inject_verifier_demo_fault: bool = False) -> list[Claim]:
    """Deterministically extract metric+quantity claims anchored to exact document spans."""
    out: list[Claim] = []
    dh = doc.dh
    for s, e in sentence_spans(doc.text):
        sent = doc.text[s:e]
        low = sent.lower()
        metric = next((m for pat, m in _METRIC_PATTERNS if pat in low), None)
        if metric is None:
            continue
        qty = parse_quantity(sent)
        if qty is None:
            continue
        num_match = _NUM_RE.search(sent)
        if not num_match:
            continue
        anchor = num_match.group(0).strip()
        value, unit = qty

        # Explicit hallucination test probe when user-uploaded file includes a mismatched claimed value
        if doc.spoofed_value is not None and len(out) == 0:
            value = float(doc.spoofed_value)
        elif inject_verifier_demo_fault:
            bucket = int(digest("probe", doc.id, s, anchor)[:6], 16) % 100
            if bucket < 8:
                value = value * 10.0

        out.append(
            Claim(
                id=f"C{len(out):03d}-{doc.id}",
                doc_id=doc.id,
                company=doc.company,
                metric=metric,
                value=value,
                unit=unit,
                start=s,
                end=e,
                quote=sent,
                anchor=anchor,
                doc_hash=dh,
                polarity=_infer_polarity(sent, metric),
            )
        )
    return out


@dataclass
class Ledger:
    """Verified evidence ledger holding both verified and rejected claim receipts."""

    claims: list[Claim] = field(default_factory=list)

    def tally(self) -> dict[str, int]:
        counts = {"VERIFIED": 0, "MISMATCH": 0, "TAMPERED": 0, "UNVERIFIABLE": 0}
        for c in self.claims:
            counts[c.status] = counts.get(c.status, 0) + 1
        return counts

    def verified(self, company: str = "") -> list[Claim]:
        return [c for c in self.claims if c.ok and (not company or c.company == company)]

    def rejected(self, company: str = "") -> list[Claim]:
        return [c for c in self.claims if not c.ok and (not company or c.company == company)]
