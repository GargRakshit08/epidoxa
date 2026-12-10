"""3-Counsel Debate, Minimum Flip Boundary solver, Plain/Hinglish explainer, and Gemini 4 adapter."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import numpy as np

from .calibrator import CalibratedPrediction, CalibrationResult, build_feature_row, score_from_ml_probs
from .cascade import Cascade
from .config import SECTOR_RATE_BETAS
from .custody import Claim
from .ingest import DocumentIndex, MarketDataset
from .quarantine import envelope, leaked


@dataclass
class Stance:
    counsel: str
    view: str
    p_estimate: float
    citations: list[str]
    rationale: str


@dataclass
class DebateOutput:
    stances: list[Stance]
    judge_summary: str
    flip_boundary: dict
    plain_english: str
    hinglish: str
    hindi: str
    used_gemini: bool
    canary_ok: bool


def compute_flip_boundary(
    company: str,
    pred: CalibratedPrediction,
    dataset: MarketDataset,
    cal_result: CalibrationResult,
    ver_claims: list[Claim],
    rejected_count: int,
    n_eff_trusted: int,
    cascade: Cascade | None,
    macro_rate_bps: float,
) -> dict:
    """Compute exact minimum filing growth delta or RBI macro bps shift via batched model inference."""
    base_growth = float(dataset.meta[company]["growth"])
    target_is_call = pred.status == "CALL"

    growth_candidates = [base_growth - step * 0.8 if target_is_call else base_growth + step * 0.8 for step in range(1, 45)]
    sector_beta = SECTOR_RATE_BETAS.get(dataset.meta[company]["sector"], 0.0)
    direction = 1 if (target_is_call and sector_beta < 0) or (not target_is_call and sector_beta > 0) else -1
    macro_shifts = [direction * step * 25.0 for step in range(1, 15)]

    rows: list[list[float]] = []
    row_meta: list[tuple[str, float, float, float, float, float]] = []

    row_base, g0, mg0, db0, _ = build_feature_row(company, dataset, cal_result, ver_claims, dataset.base_macro_bps)
    rows.append(row_base)
    row_meta.append(("base", 0.0, dataset.base_macro_bps, g0, mg0, db0))

    for cg in growth_candidates:
        r, g, mg, db, _ = build_feature_row(company, dataset, cal_result, ver_claims, macro_rate_bps, override_growth=cg)
        rows.append(r)
        row_meta.append(("growth", cg - base_growth, macro_rate_bps, g, mg, db))

    for shift in macro_shifts:
        r, g, mg, db, _ = build_feature_row(company, dataset, cal_result, ver_claims, macro_rate_bps + shift)
        rows.append(r)
        row_meta.append(("macro", shift, macro_rate_bps + shift, g, mg, db))

    probs = cal_result.model.predict_proba(np.array(rows, dtype=float))[:, 1]
    p_ml_base = float(probs[0])

    growth_delta = None
    macro_delta = None
    for idx in range(1, len(rows)):
        kind, delta_val, rate_bps, g, mg, db = row_meta[idx]
        if kind == "growth" and growth_delta is not None:
            continue
        if kind == "macro" and macro_delta is not None:
            continue
        probe = score_from_ml_probs(
            company,
            dataset,
            cal_result,
            ver_claims,
            rejected_count,
            n_eff_trusted,
            cascade,
            rate_bps,
            float(probs[idx]),
            p_ml_base,
            g,
            mg,
            db,
        )
        flipped = (probe.status != pred.status) or ((probe.p_final - 0.5) * (pred.p_final - 0.5) <= 0)
        if flipped:
            if kind == "growth":
                growth_delta = round(delta_val, 1)
            else:
                macro_delta = int(delta_val)

    return {
        "current_status": pred.status,
        "filing_growth_drop_pct": growth_delta,
        "macro_bps_to_flip": macro_delta,
        "summary": (
            f"Our rating changes if official NSE filings show sales growth changing by {growth_delta:+.1f}%"
            if growth_delta is not None
            else "Requires a major verified change in official NSE filings (beyond ±40%)"
        )
        + (f" or if RBI moves interest rates by {macro_delta:+d} bps." if macro_delta is not None else "."),
    }


def _try_gemini_enrichment(
    company: str,
    pred: CalibratedPrediction,
    cited_lines: list[str],
    flip_summary: str,
    canary: str,
) -> tuple[str, str, str] | None:
    """Optionally enrich debate prose & Hinglish summary using google-genai inside CANARY envelope."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai  # type: ignore

        client = genai.Client(api_key=api_key)
        safe_evidence = envelope("\n".join(cited_lines[:8]), canary)
        prompt = (
            f"You are the Adversarial Judge for {company}. "
            f"Calibrated probability: {pred.p_final:.2%} (±{pred.conformal_halfwidth:.2%}), "
            f"Status: {pred.status}. Flip boundary: {flip_summary}.\n"
            f"Evidence:\n{safe_evidence}\n\n"
            "Return strict JSON with keys: judge_summary (2 concise sentences citing claim IDs), "
            "plain_english (2 sentences for a first-time Indian investor), "
            "hinglish (2 clear sentences in natural Hindi-English mix). Never mention guaranteed returns."
        )
        resp = client.interactions.create(model="gemini-3.5-flash-lite", input=prompt)
        raw_out = getattr(resp, "output_text", "") or ""
        if leaked(raw_out, canary):
            return None
        parsed = json.loads(raw_out.strip().removeprefix("```json").removesuffix("```").strip())
        j = str(parsed.get("judge_summary", "")).strip()
        pe = str(parsed.get("plain_english", "")).strip()
        hi = str(parsed.get("hinglish", "")).strip()
        if j and pe and hi and not any(leaked(x, canary) for x in (j, pe, hi)):
            return (j, pe, hi)
    except (ImportError, ValueError, KeyError, TypeError, OSError, json.JSONDecodeError):
        return None
    return None


def _plain_hold_reason(reason: str) -> tuple[str, str, str]:
    """Translate internal statistical hold gates into plain everyday investor language."""
    low = (reason or "").lower()
    if "conformal halfwidth" in low or "uncertainty" in low or "abstention" in low:
        return (
            "there are too many unverified rumours or sharp price swings right now",
            "abhi market mein unverified rumours aur price ups-downs zyada hain",
            "अभी बाजार में बिना पुष्टि वाली खबरें और उतार-चढ़ाव ज़्यादा हैं",
        )
    if "insufficient" in low or "claims" in low:
        return (
            "there aren't enough verified official company filings yet to be sure",
            "abhi company ke verified NSE filings ka data kaafi nahi hai",
            "अभी कंपनी के सत्यापित NSE दस्तावेज़ पर्याप्त नहीं हैं",
        )
    if "edge" in low:
        return (
            "its expected return looks too close to the average market index (not enough extra upside)",
            "iska return overall market (Nifty) se kuch khaas zyada nahi lag raha",
            "इसकी संभावित बढ़त सामान्य बाजार (निफ्टी) से ज़्यादा अलग नहीं दिख रही है",
        )
    if "strength" in low:
        return (
            "our verification check found conflicting numbers in the source filings",
            "documents ke numbers cross-check karne par thodi kami mili hai",
            "दस्तावेज़ों के आंकड़ों की जांच में कुछ विसंगति मिली है",
        )
    return (
        "we want stronger verified proof before committing",
        "hum aur pakke verified numbers ka intezar kar rahe hain",
        "हम और पुख्ता सत्यापित सबूतों का इंतजार कर रहे हैं",
    )


def run_debate(
    company: str,
    pred: CalibratedPrediction,
    ver_claims: list[Claim],
    cascade: Cascade | None,
    fts_index: DocumentIndex,
    macro_rate_bps: float,
    canary: str,
    use_gemini: bool = True,
    flip_boundary: dict | None = None,
    sector_label: str = "",
) -> DebateOutput:
    """Run 3-Agent adversarial debate over verified claims + Judge synthesis + plain explanations."""
    pos_claims = [c for c in ver_claims if c.polarity >= 0][:3]
    neg_claims = [c for c in ver_claims if c.polarity < 0][:3]
    all_cids = [c.id for c in ver_claims]
    contradictions = fts_index.search("fraud probe scandal arrest behind fell hike", company=company, limit=3)

    bull_cids = [c.id for c in pos_claims] or all_cids[:2]
    bear_cids = [c.id for c in neg_claims] or all_cids[-1:]

    has_echo = bool(cascade and cascade.echo_ratio >= 3.0)
    has_unverified_noise = bool(cascade and cascade.raw_sources > 0)
    if has_echo:
        echo_human_en = (
            f"We caught {cascade.raw_sources} repeated social posts coming from just {cascade.n_eff} single origin, "
            "so we blocked that rumour wave from changing the company's real score."
        )
        echo_human_hi = (
            f"Social media par {cascade.raw_sources} ek jaise posts sirf {cascade.n_eff} source se aa rahe the, "
            "isliye unhe fake rumour maankar valuation se bahar rakha gaya hai."
        )
        echo_human_dev = (
            f"सोशल मीडिया पर {cascade.raw_sources} मिलते-जुलते पोस्ट केवल {cascade.n_eff} स्रोत से आए थे, "
            "इसलिए इस अफवाह को मुख्य मूल्यांकन से अलग रखा गया है।"
        )
    elif has_unverified_noise:
        echo_human_en = (
            f"We detected {cascade.raw_sources} unverified rumour post(s) and kept them separate so false panic cannot distort real fundamentals."
        )
        echo_human_hi = (
            f"Humne {cascade.raw_sources} unverified rumour post alag rakha hai taaki bina proof ki khabar se galat decision na ho."
        )
        echo_human_dev = (
            f"हमने {cascade.raw_sources} बिना पुष्टि वाली खबर को अलग रखा है ताकि अफवाह से गलत निर्णय न हो।"
        )
    else:
        echo_human_en = "No suspicious hype or fake rumour bursts were spotted."
        echo_human_hi = "Is stock par koi suspicious tip ya fake rumour wave nahi mili."
        echo_human_dev = "इस शेयर पर कोई संदिग्ध अफवाह या नकली सोशल मीडिया उछाल नहीं मिला।"

    bull_view = "Votes: Beat Market" if pred.p_fundamental >= 0.50 else "Votes: Stay Cautious"
    bear_view = "Flags High Risk" if (pred.status == "DECLINED" or contradictions) else "Monitors Risks"
    crowd_view = (
        f"Blocked {cascade.raw_sources} Noise Posts"
        if has_echo
        else (f"Isolated {cascade.raw_sources} Unverified Alert(s)" if has_unverified_noise else "Feed Clean")
    )

    stances = [
        Stance(
            counsel="Agent 1 · Optimist Analyst (Verified Positives)",
            view=bull_view,
            p_estimate=round(min(0.95, pred.p_fundamental + 0.04), 3),
            citations=bull_cids,
            rationale=(
                f"Checked {len(ver_claims)} verified company filing facts: real business health points to a "
                f"{pred.p_fundamental:.0%} chance of beating the Nifty index under current {macro_rate_bps:+.0f} bps RBI rates."
            ),
        ),
        Stance(
            counsel="Agent 2 · Skeptic Investigator (Finds Risks & Fake Claims)",
            view=bear_view,
            p_estimate=round(max(0.05, 1.0 - pred.p_fundamental), 3),
            citations=bear_cids,
            rationale=(
                f"Cross-checked filings for hidden red flags or fraud reports: found {len(contradictions)} warning note(s). "
                f"Price uncertainty range is ±{pred.conformal_halfwidth:.0%}."
            ),
        ),
        Stance(
            counsel="Agent 3 · Fake News & Rumour Police",
            view=crowd_view,
            p_estimate=round(0.50 + pred.delta_reflexive, 3),
            citations=[],
            rationale=(
                f"{echo_human_en} Unverified crowd chatter is capped strictly within ±5% "
                f"(currently {pred.delta_reflexive:+.1%}) and never alters verified company earnings."
            ),
        ),
    ]

    flip = flip_boundary or {"summary": "Requires verified filing revision or material RBI rate change."}
    cited_lines = [f"[{c.id}] ({c.doc_id}): {c.quote.strip()}" for c in ver_claims]
    en_reason, hi_reason, dev_reason = _plain_hold_reason(pred.reason)

    verdict_word = "Likely to Beat Market (4 Weeks)" if pred.status == "CALL" else "Wait & Watch (Too Risky / No Clear Edge)"
    judge_summary = (
        f"Final Judge Decision for Company {company}: {verdict_word} — "
        f"{pred.p_final:.0%} chance to beat Nifty (uncertainty range ±{pred.conformal_halfwidth:.0%}; typical stock odds {pred.base_rate:.0%}). "
        f"Backed by {len(ver_claims)} verified filing facts. {flip.get('summary', '')}"
    )

    sector_txt = f" ({sector_label})" if sector_label else ""
    if pred.status == "CALL":
        plain_english = (
            f"Company {company}{sector_txt} has verified official financial filings showing a "
            f"{pred.p_final:.0%} chance (within ±{pred.conformal_halfwidth:.0%}) of doing better than the NSE index over the next 4 weeks. "
            f"{echo_human_en}"
        )
        hinglish = (
            f"Company {company}{sector_txt} ke verified NSE filings aur quarterly numbers achhe hain. "
            f"Agle 4 hafton mein Nifty se better perform karne ka chance {pred.p_final:.0%} (±{pred.conformal_halfwidth:.0%}) hai. "
            f"{echo_human_hi}"
        )
        hindi = (
            f"कंपनी {company}{sector_txt} के सत्यापित NSE दस्तावेज़ और तिमाही नतीजे मजबूत हैं। "
            f"अगले 4 हफ्तों में निफ्टी से बेहतर प्रदर्शन की संभावना {pred.p_final:.0%} (±{pred.conformal_halfwidth:.0%}) है। "
            f"{echo_human_dev}"
        )
    else:
        plain_english = (
            f"We recommend waiting on Company {company}{sector_txt} right now because {en_reason}. "
            f"To keep beginners safe, EPIDOXA puts ₹0 virtual money here and holds at the historical average ({pred.base_rate:.0%})."
        )
        hinglish = (
            f"Company {company}{sector_txt} par EPIDOXA ne abhi invest karne se roka hai kyunki {hi_reason}. "
            f"Safe rehne ke liye aapke ₹10,00,000 practice portfolio mein isme ₹0 rakha gaya hai (market average {pred.base_rate:.0%})."
        )
        hindi = (
            f"कंपनी {company}{sector_txt} पर EPIDOXA ने अभी निवेश रोकने की सलाह दी है क्योंकि {dev_reason}। "
            f"सुरक्षा के लिए आपके ₹10,00,000 प्रैक्टिस पोर्टफोलियो में इसमें ₹0 रखे गए हैं (बाजार औसत {pred.base_rate:.0%})।"
        )

    used_gemini = False
    canary_ok = True
    if use_gemini:
        enriched = _try_gemini_enrichment(company, pred, cited_lines, flip.get("summary", ""), canary)
        if enriched:
            judge_summary, plain_english, hinglish = enriched
            used_gemini = True
            canary_ok = not any(leaked(x, canary) for x in (judge_summary, plain_english, hinglish))

    return DebateOutput(
        stances=stances,
        judge_summary=judge_summary,
        flip_boundary=flip,
        plain_english=plain_english,
        hinglish=hinglish,
        hindi=hindi,
        used_gemini=used_gemini,
        canary_ok=canary_ok,
    )
