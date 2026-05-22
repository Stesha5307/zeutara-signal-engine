#!/usr/bin/env python3
"""
main.py — Zeutara Founder Timing Signal Engine

Entry point. Run this to execute one full pipeline cycle:
    1. Fetch signals (Crunchbase or demo data)
    2. Score each signal against the Zeutara ICP using Claude AI
    3. Write passing founders to HubSpot CRM and output/scored_founders.json

Usage:
    python main.py                    # standard run
    python main.py --demo             # force demo data even if API key present
    python main.py --threshold 75     # override ICP score threshold
    python main.py --lookback 14      # only fetch signals from last 14 days

See README.md for setup instructions.
"""

import sys
import os
import argparse
import datetime

# Allow running from project root or src/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from dotenv import load_dotenv
load_dotenv()

from signal_fetcher import fetch_signals
from scorer import score_signals
from crm_writer import write_results


# ── Terminal formatting ────────────────────────────────────────────────────

def _divider(char="─", width=60):
    print(char * width)

def _header():
    _divider("═")
    print("  ZEUTARA  ·  Founder Timing Signal Engine")
    print(f"  {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    _divider("═")
    print()

def _print_summary(scored: list[dict], result: dict):
    passing = [s for s in scored if s.get("pass")]
    failing = [s for s in scored if not s.get("pass")]
    threshold = result.get("passing") and scored[0].get("threshold_used", 65)

    print()
    _divider()
    print(f"  RUN COMPLETE")
    _divider()
    print(f"  Signals scanned:   {len(scored)}")
    print(f"  Passed threshold:  {len(passing)}  (score ≥ {scored[0].get('threshold_used', 65) if scored else 65})")
    print(f"  Below threshold:   {len(failing)}")
    if result.get("hubspot_deals_created"):
        print(f"  HubSpot deals:     {result['hubspot_deals_created']} created")
    print(f"  JSON output:       {result['json_output']}")
    print()

    if passing:
        print("  ── OUTBOUND QUEUE (passed) ──────────────────────────")
        for s in passing:
            print(f"  {s.get('score'):>3}/100  {s.get('company_name', 'Unknown'):<22}  {s.get('funding_stage','')}")
            print(f"         Hook: {s.get('outreach_hook','')[:70]}...")
            print()

    if failing:
        print("  ── BELOW THRESHOLD (not queued) ─────────────────────")
        for s in failing:
            disq = s.get("disqualifiers_triggered", [])
            reason = disq[0] if disq else s.get("reasoning", "")[:60]
            print(f"  {s.get('score'):>3}/100  {s.get('company_name', 'Unknown'):<22}  {reason}")
        print()

    _divider()


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Zeutara Founder Timing Signal Engine")
    parser.add_argument("--demo",      action="store_true", help="Force demo data (ignore Crunchbase key)")
    parser.add_argument("--threshold", type=int, default=None, help="ICP score threshold (default: 65)")
    parser.add_argument("--lookback",  type=int, default=30,   help="Days to look back for signals (default: 30)")
    args = parser.parse_args()

    _header()


    # Override Crunchbase key if --demo flag set
    if args.demo:
        os.environ["CRUNCHBASE_API_KEY"] = ""

    # ── Stage 0: Fetch signals
    print("Stage 0 — Fetching signals")
    _divider()
    signals = fetch_signals(lookback_days=args.lookback)
    print(f"  Retrieved {len(signals)} raw signals\n")

    # ── Stage 1: Score
    print("Stage 1 — Scoring against Zeutara ICP")
    _divider()
    scored = score_signals(signals, threshold=args.threshold)
    print()

    # ── Stage 2: Write outputs
    print("Stage 2 — Writing outputs")
    _divider()
    result = write_results(scored)
    print(f"  JSON written: {result['json_output']}")

    # ── Summary
    _print_summary(scored, result)


if __name__ == "__main__":
    main()
