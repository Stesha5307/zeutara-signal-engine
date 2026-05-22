"""
signal_fetcher.py — Stage 0 data collection

Polls Crunchbase for recent funding announcements matching the ICP stage filters.
Falls back to bundled demo data if no API key is configured, so reviewers
can run the prototype without any external accounts.

Data shape returned (list of raw_signal dicts):
    {
        "source":        str,   # "crunchbase" | "demo"
        "company_name":  str,
        "founder_name":  str | None,
        "website":       str | None,
        "funding_stage": str,   # "seed", "series_a", etc.
        "amount_usd":    int | None,
        "announced_on":  str,   # ISO date
        "description":   str,   # company one-liner
        "location":      str | None,
        "headcount":     str | None,  # e.g. "1-10", "11-50"
        "linkedin_url":  str | None,
        "raw":           dict,  # full original payload for debugging
    }
"""

import os
import json
import datetime
import requests
from typing import Optional


# ── Demo data ──────────────────────────────────────────────────────────────
# Realistic fictional signals used when no Crunchbase key is present.
# Designed to exercise all scoring paths: high-score, borderline, and disqualified.

DEMO_SIGNALS = [
    {
        "source": "demo",
        "company_name": "Stackform",
        "founder_name": "Priya Mehta",
        "website": "https://stackform.io",
        "funding_stage": "seed",
        "amount_usd": 2_400_000,
        "announced_on": (datetime.date.today() - datetime.timedelta(days=12)).isoformat(),
        "description": (
            "Stackform builds AI-powered revenue operations tooling for B2B SaaS teams. "
            "The company raised a $2.4M seed round and has since posted four open roles "
            "in sales development and growth. CEO Priya Mehta recently tweeted asking "
            "for recommended outbound playbooks for an early-stage SaaS."
        ),
        "location": "San Francisco, CA, United States",
        "headcount": "6",
        "linkedin_url": "https://linkedin.com/company/stackform",
        "raw": {},
    },
    {
        "source": "demo",
        "company_name": "Cloverleaf AI",
        "founder_name": "James Okafor",
        "website": "https://cloverleaf.ai",
        "funding_stage": "series_a",
        "amount_usd": 7_800_000,
        "announced_on": (datetime.date.today() - datetime.timedelta(days=45)).isoformat(),
        "description": (
            "Cloverleaf AI provides vertical SaaS for property management teams. "
            "Raised a $7.8M Series A. Team of 18. Currently hiring a VP of Sales "
            "but the role has been open for three months with no hire. "
            "Founder James Okafor spoke at a PropTech conference about needing to "
            "build a repeatable outbound motion before their runway is consumed."
        ),
        "location": "Austin, TX, United States",
        "headcount": "18",
        "linkedin_url": "https://linkedin.com/company/cloverleaf-ai",
        "raw": {},
    },
    {
        "source": "demo",
        "company_name": "Fable Commerce",
        "founder_name": "Sophie Reyes",
        "website": "https://fablecommerce.com",
        "funding_stage": "pre_seed",
        "amount_usd": 850_000,
        "announced_on": (datetime.date.today() - datetime.timedelta(days=6)).isoformat(),
        "description": (
            "Fable Commerce is a marketplace connecting independent bookshops with "
            "online buyers. Raised $850K pre-seed. Consumer-facing, B2C model. "
            "Team of 4. Building product, no GTM motion yet."
        ),
        "location": "London, United Kingdom",
        "headcount": "4",
        "linkedin_url": None,
        "raw": {},
    },
    {
        "source": "demo",
        "company_name": "Northlane",
        "founder_name": "Akira Tanaka",
        "website": "https://northlane.dev",
        "funding_stage": "seed",
        "amount_usd": 3_100_000,
        "announced_on": (datetime.date.today() - datetime.timedelta(days=3)).isoformat(),
        "description": (
            "Northlane is a developer-tools company building API security tooling "
            "for mid-market engineering teams. Raised a $3.1M seed round two weeks ago. "
            "Team of 9. Founder Akira Tanaka posted on LinkedIn yesterday: "
            "'We have the product. Now we need to figure out how to sell it. "
            "Any recommendations for B2B outbound for a deeply technical product?'"
        ),
        "location": "New York, NY, United States",
        "headcount": "9",
        "linkedin_url": "https://linkedin.com/company/northlane",
        "raw": {},
    },
    {
        "source": "demo",
        "company_name": "Meridian Health AI",
        "founder_name": "Dr. Camille Blanc",
        "website": "https://meridianhealth.ai",
        "funding_stage": "series_a",
        "amount_usd": 6_500_000,
        "announced_on": (datetime.date.today() - datetime.timedelta(days=20)).isoformat(),
        "description": (
            "Meridian Health AI builds diagnostic decision-support tools for "
            "hospital networks. $6.5M Series A. 22 employees. "
            "Regulated healthtech — FDA-cleared software. "
            "Strong existing sales team of 4 reps."
        ),
        "location": "Boston, MA, United States",
        "headcount": "22",
        "linkedin_url": "https://linkedin.com/company/meridian-health-ai",
        "raw": {},
    },
    {
        "source": "demo",
        "company_name": "Auxilio",
        "founder_name": "Maria Gonzalez",
        "website": "https://auxilio.io",
        "funding_stage": "seed",
        "amount_usd": 1_750_000,
        "announced_on": (datetime.date.today() - datetime.timedelta(days=8)).isoformat(),
        "description": (
            "Auxilio builds AI-powered back-office automation for professional "
            "services firms — accountants, law firms, consultancies. "
            "Raised a $1.75M seed. Team of 7. "
            "Launched on ProductHunt last week, ranked #2 product of the day. "
            "Founder Maria Gonzalez actively engaging with comments, "
            "asking how to convert product interest into enterprise pipeline."
        ),
        "location": "Toronto, Canada",
        "headcount": "7",
        "linkedin_url": "https://linkedin.com/company/auxilio-io",
        "raw": {},
    },
]


# ── Crunchbase fetcher ─────────────────────────────────────────────────────

def _crunchbase_headers(api_key: str) -> dict:
    return {
        "X-cb-user-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _fetch_crunchbase(api_key: str, lookback_days: int = 30) -> list[dict]:
    """
    Calls the Crunchbase Basic API to pull recent funding rounds.
    Returns a list of raw_signal dicts in the standard shape.
    
    Rate limits: Crunchbase Basic allows 200 requests/minute.
    We make 1 request per run — well within limits.
    """
    cutoff = (datetime.date.today() - datetime.timedelta(days=lookback_days)).isoformat()

    url = "https://api.crunchbase.com/api/v4/searches/funding_rounds"
    payload = {
        "field_ids": [
            "identifier",
            "announced_on",
            "investment_type",
            "money_raised",
            "funded_organization_identifier",
            "funded_organization_description",
            "funded_organization_location",
            "funded_organization_num_employees_enum",
            "funded_organization_website",
        ],
        "predicate_filters": [
            {
                "field_id": "announced_on",
                "operator_id": "gte",
                "values": [cutoff],
            },
            {
                "field_id": "investment_type",
                "operator_id": "includes",
                "values": ["pre_seed", "seed", "series_a"],
            },
        ],
        "order": [{"field_id": "announced_on", "sort": "desc"}],
        "limit": 100,
    }

    try:
        resp = requests.post(
            url,
            headers=_crunchbase_headers(api_key),
            json=payload,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        print(f"  [signal_fetcher] Crunchbase API error: {e} — falling back to demo data")
        return []

    signals = []
    for entity in data.get("entities", []):
        props = entity.get("properties", {})
        org = props.get("funded_organization_identifier", {})
        loc_list = props.get("funded_organization_location", [])
        location = loc_list[0].get("value") if loc_list else None
        money = props.get("money_raised", {})
        amount = money.get("value_usd") if money else None

        signals.append({
            "source": "crunchbase",
            "company_name": org.get("value", "Unknown"),
            "founder_name": None,       # Crunchbase Basic doesn't return people
            "website": props.get("funded_organization_website", {}).get("value"),
            "funding_stage": props.get("investment_type", "unknown"),
            "amount_usd": amount,
            "announced_on": props.get("announced_on", ""),
            "description": props.get("funded_organization_description", ""),
            "location": location,
            "headcount": props.get("funded_organization_num_employees_enum"),
            "linkedin_url": None,
            "raw": props,
        })

    return signals


# ── Public interface ───────────────────────────────────────────────────────

def fetch_signals(lookback_days: int = 30) -> list[dict]:
    """
    Main entry point. Returns a list of raw signals.
    Uses Crunchbase if CRUNCHBASE_API_KEY is set; otherwise returns demo data.
    """
    api_key = os.getenv("CRUNCHBASE_API_KEY", "").strip()

    if api_key:
        print(f"  [signal_fetcher] Polling Crunchbase (last {lookback_days} days)...")
        signals = _fetch_crunchbase(api_key, lookback_days)
        if signals:
            print(f"  [signal_fetcher] Retrieved {len(signals)} signals from Crunchbase")
            return signals
        print("  [signal_fetcher] No Crunchbase results — falling back to demo data")

    print("  [signal_fetcher] Running on demo data (set CRUNCHBASE_API_KEY to use live data)")
    return DEMO_SIGNALS
