# Zeutara — Founder Timing Signal Engine

**Prototype for Zeutara Analyst Screening Assignment**

This is a working prototype of the most load-bearing component in the Zeutara BD pipeline: the system that determines *who to contact and when* by monitoring public signals that indicate a founder has just developed an execution gap.

---

## What it does

The engine runs one complete pipeline cycle:

1. **Fetch** — polls Crunchbase for recent funding announcements (pre-seed, seed, Series A) matching the ICP stage filters. Falls back to bundled demo data if no API key is present.
2. **Score** — sends each signal to Claude (claude-sonnet-4-20250514) with the full Zeutara ICP definition as context. Returns a structured score (0–100) with per-dimension breakdown, a gap hypothesis, and a personalised outreach hook for the analyst.
3. **Write** — founders scoring ≥ 65 are written to `output/scored_founders_<timestamp>.json`. If a HubSpot token is configured, a Contact + Deal is created in the CRM automatically.

---

## Why this component

Every other part of the pipeline (CRM, sequencer, proposal tool) is an off-the-shelf commodity. The scoring engine is the one component that cannot be bought — it encodes the *judgment* about which founders are worth reaching out to and why. The entire pipeline's ROI depends on outreach quality, not volume. A sequence sent to the right founder at the right moment achieves 3–5x the reply rate of a nominally qualified founder at a random moment.

See Section 4 of the defending paper for the full argument.

---

## Quickstart (under 15 minutes from clone to first output)

### 1. Clone and install

```bash
git clone https://github.com/your-username/zeutara-signal-engine
cd zeutara-signal-engine
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Open `.env` and set your Anthropic API key:

```
ANTHROPIC_API_KEY=sk-ant-...
```

Get a key at [console.anthropic.com](https://console.anthropic.com) — the prototype uses `claude-sonnet-4-20250514` and costs approximately $0.02–0.05 per full run on demo data (6 signals × ~500 tokens each).

**All other keys are optional.** Without them, the engine runs on bundled demo data and writes output to `output/` instead of HubSpot.

### 3. Run

```bash
python main.py
```

That's it. Output is in `output/scored_founders_<timestamp>.json`.

### Demo run (no API keys except Anthropic)

```bash
python main.py --demo
```

---

## Options

```
python main.py --demo            Force demo data (ignore Crunchbase key)
python main.py --threshold 75    Override ICP score pass threshold (default: 65)
python main.py --lookback 14     Only fetch signals from last 14 days
```

---

## Project structure

```
zeutara-signal-engine/
├── main.py                  Entry point — orchestrates the full pipeline
├── requirements.txt
├── .env.example             Copy to .env and fill in keys
├── src/
│   ├── icp_config.py        ICP definition — single source of truth
│   ├── signal_fetcher.py    Crunchbase poller + demo data fallback
│   ├── scorer.py            Claude AI ICP scoring engine
│   └── crm_writer.py        HubSpot writer + JSON output
├── output/                  Scored founder JSON files (created on first run)
└── tests/
    └── test_scorer.py       Unit tests for scoring logic
```

---

## Output format

`output/scored_founders_<timestamp>.json`:

```json
{
  "run_id": "20260521_143022",
  "run_timestamp": "2026-05-21T14:30:22",
  "total_signals": 6,
  "passing": 4,
  "failing": 2,
  "threshold_used": 65,
  "founders": [
    {
      "company_name": "Northlane",
      "founder_name": "Akira Tanaka",
      "funding_stage": "seed",
      "amount_usd": 3100000,
      "score": 92,
      "pass": true,
      "dimension_scores": {
        "timing_trigger_present": 25,
        "funding_stage_match": 20,
        ...
      },
      "disqualifiers_triggered": [],
      "gap_hypothesis": "Founder has a technical B2B product and no outbound motion — classic early-stage sales pipeline gap.",
      "outreach_hook": "Saw your LinkedIn post about building outbound for a technical product — that's exactly the problem Zeutara solves for seed-stage B2B founders.",
      "confidence": "high",
      "reasoning": "Strong timing trigger (public ask for help), recent seed raise, B2B SaaS, small team, clear execution gap. No disqualifiers."
    }
  ]
}
```

---

## ICP configuration

The ICP definition lives in `src/icp_config.py`. Changing it automatically changes scoring behaviour — no prompt editing required. Key parameters:

| Parameter | Default | Effect |
|---|---|---|
| `raise_amount_usd_min` | $500K | Filters out too-early pre-revenue |
| `raise_amount_usd_max` | $8M | Filters out companies that can hire full-time |
| `pass_threshold` | 65 | Overridden by `--threshold` or `ICP_SCORE_THRESHOLD` env var |
| `raise_recency_months` | 18 | Only founders who raised recently |

---

## Optional integrations

### Crunchbase (live signals)

Set `CRUNCHBASE_API_KEY` in `.env`. Get a key at [data.crunchbase.com](https://data.crunchbase.com/docs). The free Basic tier is sufficient for this prototype (200 requests/minute; we make 1 per run).

### HubSpot (CRM write)

Set `HUBSPOT_ACCESS_TOKEN` in `.env`. Create a Private App in HubSpot at Settings → Integrations → Private Apps with `crm.objects.contacts.write` and `crm.objects.deals.write` scopes.

---

## What this prototype does NOT do

Deliberately out of scope ("If I had two more days" - here are some things I would consider adding):

- **LinkedIn hiring signal detection** — requires Playwright + LinkedIn auth; adds the highest-value timing trigger. Next component to build.
- **X/Twitter intent monitoring** — requires Twitter API v2 subscription ($100/month). Would add 15–20 points of signal quality.
- **SEC EDGAR cap table events** — EDGAR has a free API; integration is straightforward but not yet wired.
- **Make.com automation layer** — the scored output JSON is designed to be consumed by a Make.com webhook trigger that fires the HubSpot sequence automatically. Not implemented here.
- **Analyst brief generation** — each passing founder should get a one-page PDF brief auto-generated before the analyst reviews. Would cut analyst review time from ~5 minutes to ~90 seconds per founder.
- **Batch enrichment via Apollo** — currently relies on Crunchbase data only. Apollo enrichment would add email addresses, LinkedIn URLs, and better headcount data.
- **Scheduling** — run this on a cron job (e.g. `0 7 * * *` for a 7am daily run) or as a GitHub Actions workflow.

---

## Running tests

```bash
python -m pytest tests/ -v
```

---

## AI tools used

- **Claude (Anthropic)** — core ICP scoring engine; also used for architecture design and this README
- **Gemmini** — benchmark research for the defending paper
