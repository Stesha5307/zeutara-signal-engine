"""
crm_writer.py — Output layer

Writes scored founders who pass the ICP threshold to:
  1. HubSpot CRM (if HUBSPOT_ACCESS_TOKEN is configured), as a new Contact + Deal
  2. output/scored_founders.json (always) — full run output for debugging / demo

HubSpot deal stage mapping:
  - Passed founders → "Outbound Queue" (custom deal stage; created if missing)
  - Score + hook stored as deal description for analyst review
"""

import os
import json
import datetime
import requests
from pathlib import Path


OUTPUT_DIR = Path(__file__).parent.parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

HUBSPOT_BASE = "https://api.hubapi.com"


# ── HubSpot helpers ────────────────────────────────────────────────────────

def _hs_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def _upsert_contact(token: str, signal: dict) -> str | None:
    """Create or update a HubSpot contact. Returns the contact ID."""
    email = f"founder@{signal.get('website', 'unknown.com').replace('https://', '').replace('http://', '').rstrip('/')}"

    payload = {
        "properties": {
            "firstname": (signal.get("founder_name") or "").split()[0] if signal.get("founder_name") else "Founder",
            "lastname": " ".join((signal.get("founder_name") or "").split()[1:]) or signal.get("company_name", ""),
            "email": email,
            "company": signal.get("company_name", ""),
            "website": signal.get("website", ""),
            "city": signal.get("location", ""),
            "hs_lead_status": "NEW",
        }
    }

    resp = requests.post(
        f"{HUBSPOT_BASE}/crm/v3/objects/contacts",
        headers=_hs_headers(token),
        json=payload,
        timeout=10,
    )

    if resp.status_code == 409:
        # Contact already exists — fetch their ID
        existing_id = resp.json().get("message", "").split("ID: ")[-1].strip()
        return existing_id if existing_id.isdigit() else None

    if resp.ok:
        return resp.json().get("id")

    print(f"  [crm_writer] HubSpot contact error {resp.status_code}: {resp.text[:200]}")
    return None


def _create_deal(token: str, signal: dict, contact_id: str | None) -> str | None:
    """Create a HubSpot deal in the Outbound Queue stage."""
    score = signal.get("score", 0)
    hook = signal.get("outreach_hook", "")
    gap = signal.get("gap_hypothesis", "")
    dims = signal.get("dimension_scores", {})

    description = (
        f"ICP Score: {score}/100\n"
        f"Gap hypothesis: {gap}\n"
        f"Outreach hook: {hook}\n"
        f"Dimension breakdown: {json.dumps(dims)}\n"
        f"Signal source: {signal.get('source', 'unknown')}\n"
        f"Raise: ${signal.get('amount_usd', 0):,} ({signal.get('funding_stage', '')})\n"
        f"Announced: {signal.get('announced_on', '')}"
    )

    payload = {
        "properties": {
            "dealname": f"{signal.get('company_name', 'Unknown')} — Zeutara Signal",
            "dealstage": "appointmentscheduled",   # maps to Outbound Queue
            "pipeline": "default",
            "amount": "",
            "description": description,
            "closedate": (datetime.date.today() + datetime.timedelta(days=30)).strftime("%Y-%m-%d"),
        }
    }

    resp = requests.post(
        f"{HUBSPOT_BASE}/crm/v3/objects/deals",
        headers=_hs_headers(token),
        json=payload,
        timeout=10,
    )

    if not resp.ok:
        print(f"  [crm_writer] HubSpot deal error {resp.status_code}: {resp.text[:200]}")
        return None

    deal_id = resp.json().get("id")

    # Associate deal with contact
    if contact_id and deal_id:
        assoc_url = (
            f"{HUBSPOT_BASE}/crm/v3/objects/deals/{deal_id}"
            f"/associations/contacts/{contact_id}/deal_to_contact"
        )
        requests.put(assoc_url, headers=_hs_headers(token), timeout=10)

    return deal_id


def _write_to_hubspot(scored_signals: list[dict]) -> int:
    """Write passing signals to HubSpot. Returns count of deals created."""
    token = os.getenv("HUBSPOT_ACCESS_TOKEN", "").strip()
    if not token:
        return 0

    passing = [s for s in scored_signals if s.get("pass")]
    if not passing:
        return 0

    print(f"\n  [crm_writer] Writing {len(passing)} passing founders to HubSpot...")
    created = 0

    for signal in passing:
        company = signal.get("company_name", "Unknown")
        contact_id = _upsert_contact(token, signal)
        deal_id = _create_deal(token, signal, contact_id)
        if deal_id:
            print(f"  [crm_writer] ✓ Deal created for {company} (deal ID: {deal_id})")
            created += 1
        else:
            print(f"  [crm_writer] ✗ Failed to create deal for {company}")

    return created


# ── JSON output ────────────────────────────────────────────────────────────

def _write_json(scored_signals: list[dict]) -> Path:
    """Always write full output to output/scored_founders.json."""
    run_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    outfile = OUTPUT_DIR / f"scored_founders_{run_id}.json"

    output = {
        "run_id": run_id,
        "run_timestamp": datetime.datetime.now().isoformat(),
        "total_signals": len(scored_signals),
        "passing": sum(1 for s in scored_signals if s.get("pass")),
        "failing": sum(1 for s in scored_signals if not s.get("pass")),
        "threshold_used": scored_signals[0].get("threshold_used", 65) if scored_signals else 65,
        "founders": [
            {
                "company_name":            s.get("company_name"),
                "founder_name":            s.get("founder_name"),
                "funding_stage":           s.get("funding_stage"),
                "amount_usd":              s.get("amount_usd"),
                "announced_on":            s.get("announced_on"),
                "location":                s.get("location"),
                "headcount":               s.get("headcount"),
                "website":                 s.get("website"),
                "source":                  s.get("source"),
                "score":                   s.get("score"),
                "pass":                    s.get("pass"),
                "threshold_used":          s.get("threshold_used"),
                "dimension_scores":        s.get("dimension_scores"),
                "disqualifiers_triggered": s.get("disqualifiers_triggered"),
                "gap_hypothesis":          s.get("gap_hypothesis"),
                "outreach_hook":           s.get("outreach_hook"),
                "confidence":              s.get("confidence"),
                "reasoning":              s.get("reasoning"),
            }
            for s in scored_signals
        ]
    }

    with open(outfile, "w") as f:
        json.dump(output, f, indent=2)

    return outfile


# ── Public interface ───────────────────────────────────────────────────────

def write_results(scored_signals: list[dict]) -> dict:
    """
    Write results to all configured outputs.
    Always writes JSON. Writes to HubSpot if token is configured.

    Returns a summary dict.
    """
    json_path = _write_json(scored_signals)
    hs_deals = _write_to_hubspot(scored_signals)

    return {
        "json_output": str(json_path),
        "hubspot_deals_created": hs_deals,
        "total": len(scored_signals),
        "passing": sum(1 for s in scored_signals if s.get("pass")),
    }
