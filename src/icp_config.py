"""
icp_config.py — Zeutara ICP definition

Single source of truth for what constitutes an ideal Zeutara client.
The AI scorer receives this as structured context so scoring is consistent
and auditable. Changing the ICP here automatically changes scoring behaviour
without touching prompt logic.
"""

ICP = {
    "firm": "Zeutara",
    "positioning": (
        "Execution architecture for founders — sales pipeline, AI automation, "
        "GTM motion, capital raise. Consulting fees plus monthly retainers. "
        "Industry-agnostic. Pre-seed through Series A."
    ),
    "positive_signals": {
        "funding_stage": [
            "pre-seed (raised)",
            "seed",
            "series_a"
        ],
        "raise_recency_months": 18,          # must have raised within this window
        "raise_amount_usd_min": 500_000,
        "raise_amount_usd_max": 8_000_000,
        "headcount_min": 3,
        "headcount_max": 25,
        "business_models": [
            "B2B SaaS",
            "marketplace",
            "tech-enabled services",
            "developer tools",
            "vertical SaaS",
        ],
        "geographies": ["United States", "United Kingdom", "Canada"],
        "execution_gaps": [
            "sales pipeline build",
            "go-to-market motion",
            "AI automation",
            "capital raise preparation",
            "outbound sales",
            "revenue operations",
        ],
        "timing_triggers": [
            "announced new funding round",
            "posted multiple sales/marketing/growth job openings",
            "launched new product publicly",
            "founder publicly asking for GTM or sales advice",
            "cap table event (secondary, SAFE conversion)",
        ],
    },
    "disqualifiers": [
        "pre-revenue and still building product (no GTM yet)",
        "consumer app or B2C model",
        "ARR above 3 million USD (can hire full-time exec)",
        "headcount above 30 (execution gap likely closeable by hiring)",
        "already has full-time VP of Sales or CMO in role",
        "regulated industry without compliance advisory in scope (fintech, healthtech)",
        "raise older than 18 months (runway concern)",
        "outside target geographies",
        "non-English-language primary market",
    ],
    "scoring_rubric": {
        "timing_trigger_present":     25,   # max points — the most important signal
        "funding_stage_match":        20,
        "raise_recency_match":        15,
        "business_model_match":       15,
        "headcount_match":            10,
        "execution_gap_identifiable": 10,
        "geography_match":             5,
        # disqualifiers subtract from total; any hard disqualifier caps score at 20
    },
    "pass_threshold": 65,   # overridden by ICP_SCORE_THRESHOLD env var if set
}
