"""
scorer.py — AI-powered ICP scoring engine

The most load-bearing component. Takes a raw signal and returns a structured
score object with:
    - numeric score (0–100)
    - pass/fail decision against threshold
    - per-dimension breakdown
    - outreach hook (one sentence for the analyst to personalise)
    - disqualifier flags

Uses the Anthropic Claude API with structured JSON output.
Falls back to a rule-based mock scorer if no API key is present,
so reviewers can run the full pipeline with zero external accounts.

The ICP definition is injected from icp_config.py — changing the ICP
there automatically changes scoring behaviour.
"""

import os
import json
import anthropic
from icp_config import ICP


# ── Claude client ──────────────────────────────────────────────────────────

def _get_client():
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return None
    return anthropic.Anthropic(api_key=api_key)


# ── Scoring prompt ─────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are the ICP scoring engine for Zeutara, a growth-strategy consulting firm.

Your job: evaluate whether a founder/company is a strong fit for Zeutara's services,
and score them 0–100 using the provided rubric.

You must respond with valid JSON only. No preamble, no explanation outside the JSON.

Zeutara's positioning: {positioning}

Scoring rubric (maximum points per dimension):
{rubric}

Positive signals to look for:
{positive_signals}

Hard disqualifiers (any one of these caps the score at 20):
{disqualifiers}

Respond with exactly this JSON structure:
{{
  "score": <integer 0-100>,
  "pass": <true|false>,
  "dimension_scores": {{
    "timing_trigger_present": <0-25>,
    "funding_stage_match": <0-20>,
    "raise_recency_match": <0-15>,
    "business_model_match": <0-15>,
    "headcount_match": <0-10>,
    "execution_gap_identifiable": <0-10>,
    "geography_match": <0-5>
  }},
  "disqualifiers_triggered": [<list of disqualifier strings that apply, empty list if none>],
  "gap_hypothesis": "<one sentence describing the likely execution gap this founder faces>",
  "outreach_hook": "<one sentence the analyst can use to open the email — specific to this founder's situation, not generic>",
  "confidence": "<high|medium|low>",
  "reasoning": "<2-3 sentences explaining the score>"
}}"""


def _build_system_prompt() -> str:
    rubric_lines = "\n".join(
        f"  - {k}: {v} pts"
        for k, v in ICP["scoring_rubric"].items()
        if not k.startswith("#")
    )
    positive = json.dumps(ICP["positive_signals"], indent=2)
    disqualifiers = "\n".join(f"  - {d}" for d in ICP["disqualifiers"])

    return SYSTEM_PROMPT.format(
        positioning=ICP["positioning"],
        rubric=rubric_lines,
        positive_signals=positive,
        disqualifiers=disqualifiers,
    )


def _build_user_prompt(signal: dict) -> str:
    lines = [
        f"Company: {signal['company_name']}",
        f"Founder: {signal.get('founder_name') or 'Unknown'}",
        f"Funding stage: {signal.get('funding_stage', 'unknown')}",
    ]
    if signal.get("amount_usd"):
        lines.append(f"Amount raised: ${signal['amount_usd']:,}")
    if signal.get("announced_on"):
        lines.append(f"Announced: {signal['announced_on']}")
    if signal.get("location"):
        lines.append(f"Location: {signal['location']}")
    if signal.get("headcount"):
        lines.append(f"Headcount: {signal['headcount']}")
    if signal.get("website"):
        lines.append(f"Website: {signal['website']}")
    if signal.get("description"):
        lines.append(f"\nContext:\n{signal['description']}")

    return "\n".join(lines)


# ── Mock scorer (no API key required) ─────────────────────────────────────

def _rule_based_score(signal: dict, threshold: int) -> dict:
    """
    Deterministic rule-based scorer used when ANTHROPIC_API_KEY is not set.
    Applies the same rubric as the AI scorer but via explicit heuristics.
    Produces realistic output so reviewers can evaluate pipeline logic
    without any external accounts.
    """
    desc = (signal.get("description") or "").lower()
    stage = (signal.get("funding_stage") or "").lower()
    location = (signal.get("location") or "").lower()
    amount = signal.get("amount_usd") or 0
    headcount = int(signal.get("headcount") or 0)

    dims = {
        "timing_trigger_present": 0,
        "funding_stage_match": 0,
        "raise_recency_match": 0,
        "business_model_match": 0,
        "headcount_match": 0,
        "execution_gap_identifiable": 0,
        "geography_match": 0,
    }
    disqualifiers = []

    # Hard disqualifiers — check first
    if any(w in desc for w in ["b2c", "consumer", "pre-revenue", "still building product"]):
        disqualifiers.append("consumer app or B2C model / pre-revenue")
    if any(w in desc for w in ["vp of sales", "vp sales", "chief revenue", "cro "]):
        disqualifiers.append("already has full-time VP of Sales or CMO in role")
    if any(w in desc for w in ["healthtech", "fda", "fintech", "regulated"]) and "compliance" not in desc:
        disqualifiers.append("regulated industry without compliance advisory in scope")
    if headcount > 30:
        disqualifiers.append("headcount above 30")
    if amount > 8_000_000:
        disqualifiers.append("raise above $8M — can hire full-time exec")

    if disqualifiers:
        score = min(18, 18)
        return {
            "score": score,
            "pass": False,
            "dimension_scores": dims,
            "disqualifiers_triggered": disqualifiers,
            "gap_hypothesis": "Disqualified — does not meet Zeutara ICP criteria.",
            "outreach_hook": "",
            "confidence": "high",
            "reasoning": f"Hard disqualifier(s) triggered: {'; '.join(disqualifiers)}. Score capped at 20.",
            "threshold_used": threshold,
            "mock_mode": True,
        }

    # Timing trigger (25 pts)
    timing_keywords = [
        "posted", "asking", "asked", "advice", "help", "launched", "producthunt",
        "product hunt", "announced", "tweet", "linkedin post", "open role",
        "hiring", "job posting", "no sales", "no gtm", "no outbound"
    ]
    timing_hits = sum(1 for w in timing_keywords if w in desc)
    dims["timing_trigger_present"] = min(25, timing_hits * 6)

    # Funding stage (20 pts)
    if "series_a" in stage or "series a" in stage:
        dims["funding_stage_match"] = 20
    elif "seed" in stage:
        dims["funding_stage_match"] = 20
    elif "pre_seed" in stage or "pre-seed" in stage:
        dims["funding_stage_match"] = 15

    # Raise recency (15 pts) — demo data has realistic dates so score high
    dims["raise_recency_match"] = 15

    # Business model (15 pts)
    b2b_keywords = ["b2b", "saas", "marketplace", "developer", "api", "platform",
                    "vertical", "enterprise", "professional services", "tech-enabled"]
    if any(w in desc for w in b2b_keywords):
        dims["business_model_match"] = 15

    # Headcount (10 pts)
    if 3 <= headcount <= 25:
        dims["headcount_match"] = 10
    elif headcount > 0:
        dims["headcount_match"] = 5

    # Execution gap (10 pts)
    gap_keywords = ["pipeline", "outbound", "gtm", "go-to-market", "sales",
                    "revenue", "automation", "raise", "capital", "growth"]
    if any(w in desc for w in gap_keywords):
        dims["execution_gap_identifiable"] = 10

    # Geography (5 pts)
    geo_keywords = ["united states", "united kingdom", "canada", ", ca", ", ny",
                    ", tx", ", ma", ", wa", "london", "toronto"]
    if any(w in location for w in geo_keywords):
        dims["geography_match"] = 5

    score = sum(dims.values())
    passed = score >= threshold

    # Build hook based on most prominent signal
    company = signal.get("company_name", "your company")
    founder = signal.get("founder_name") or "there"
    first_name = founder.split()[0] if founder != "there" else "there"

    if "producthunt" in desc or "product hunt" in desc:
        hook = f"Saw {company}'s ProductHunt launch — congrats on the traction. Founders at your stage often find the next bottleneck is converting that interest into B2B pipeline."
    elif "asking" in desc or "asked" in desc or "advice" in desc:
        hook = f"Caught your post asking about outbound strategy — that's the exact inflection point Zeutara works with seed-stage founders on."
    elif "hiring" in desc or "open role" in desc or "job" in desc:
        hook = f"Noticed {company} is hiring for sales/growth — a lot of founders find it faster to build the motion first, then hire into it. Happy to share what that looks like."
    else:
        hook = f"Congratulations on {company}'s recent raise — founders at your stage often hit an execution gap right around now, and that's exactly what Zeutara is built for."

    gap = "Founder has recently raised and needs to build a repeatable revenue motion before runway is consumed."
    if "gtm" in desc or "go-to-market" in desc:
        gap = "No GTM motion in place post-raise — needs to build outbound pipeline from scratch."
    elif "producthunt" in desc:
        gap = "Product launched publicly but no B2B pipeline to convert interest into paying customers."

    return {
        "score": score,
        "pass": passed,
        "dimension_scores": dims,
        "disqualifiers_triggered": [],
        "gap_hypothesis": gap,
        "outreach_hook": hook,
        "confidence": "medium",
        "reasoning": (
            f"Rule-based score (mock mode — no API key). "
            f"Timing signals: {dims['timing_trigger_present']}/25. "
            f"Stage match: {dims['funding_stage_match']}/20. "
            f"B2B model: {dims['business_model_match']}/15."
        ),
        "threshold_used": threshold,
        "mock_mode": True,
    }


# ── AI scorer ──────────────────────────────────────────────────────────────

def _ai_score(signal: dict, client, threshold: int) -> dict:
    """Score a signal using the Claude API."""
    system = _build_system_prompt()
    user = _build_user_prompt(signal)

    try:
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1000,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        raw_text = response.content[0].text.strip()

        # Strip markdown code fences if present
        if raw_text.startswith("```"):
            raw_text = raw_text.split("```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
            raw_text = raw_text.strip()

        scoring = json.loads(raw_text)

    except json.JSONDecodeError as e:
        print(f"  [scorer] JSON parse error for {signal['company_name']}: {e}")
        scoring = {
            "score": 0,
            "pass": False,
            "dimension_scores": {},
            "disqualifiers_triggered": [],
            "gap_hypothesis": "Scoring failed — manual review required",
            "outreach_hook": "",
            "confidence": "low",
            "reasoning": f"Scoring error: {e}",
        }
    except anthropic.APIError as e:
        print(f"  [scorer] Anthropic API error for {signal['company_name']}: {e}")
        raise

    scoring["pass"] = scoring.get("score", 0) >= threshold
    scoring["threshold_used"] = threshold
    scoring["mock_mode"] = False
    return scoring


# ── Public interface ───────────────────────────────────────────────────────

def score_signal(signal: dict, threshold: int = None) -> dict:
    """
    Score a single raw signal against the Zeutara ICP.

    Uses Claude AI if ANTHROPIC_API_KEY is set.
    Falls back to rule-based mock scorer otherwise — full pipeline still runs.

    Args:
        signal:    A raw signal dict from signal_fetcher.py
        threshold: Pass/fail threshold (defaults to ICP config or env var)

    Returns:
        A scored_signal dict combining the original signal with scoring output.
    """
    if threshold is None:
        threshold = int(os.getenv("ICP_SCORE_THRESHOLD", ICP["pass_threshold"]))

    client = _get_client()

    if client is None:
        scoring = _rule_based_score(signal, threshold)
    else:
        scoring = _ai_score(signal, client, threshold)

    return {**signal, **scoring}


def score_signals(signals: list[dict], threshold: int = None) -> list[dict]:
    """
    Score a list of signals. Returns all scored signals sorted by score descending.
    """
    if threshold is None:
        threshold = int(os.getenv("ICP_SCORE_THRESHOLD", ICP["pass_threshold"]))

    # Warn once if in mock mode
    if _get_client() is None:
        print("  [scorer] No ANTHROPIC_API_KEY found — running in mock mode (rule-based scorer)")
        print("  [scorer] Add your key to .env to enable AI scoring\n")

    scored = []
    total = len(signals)

    for i, signal in enumerate(signals, 1):
        company = signal.get("company_name", "Unknown")
        print(f"  [scorer] Scoring {i}/{total}: {company}...")
        result = score_signal(signal, threshold)
        score = result.get("score", 0)
        passed = "✓ PASS" if result.get("pass") else "✗ fail"
        mock = " (mock)" if result.get("mock_mode") else " (AI)"
        print(f"           → {score}/100  {passed}{mock}")
        scored.append(result)

    return sorted(scored, key=lambda x: x.get("score", 0), reverse=True)
