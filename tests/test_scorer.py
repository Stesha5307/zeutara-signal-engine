"""
test_scorer.py — Unit tests for ICP scoring logic

Tests the scorer against known signals to verify:
- High-fit founders pass
- Disqualified founders are capped
- Threshold logic works correctly
- Output structure is complete
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest
from unittest.mock import patch, MagicMock
from scorer import score_signal, _build_user_prompt, _build_system_prompt
from icp_config import ICP


# ── Fixtures ───────────────────────────────────────────────────────────────

STRONG_SIGNAL = {
    "source": "demo",
    "company_name": "Northlane",
    "founder_name": "Akira Tanaka",
    "website": "https://northlane.dev",
    "funding_stage": "seed",
    "amount_usd": 3_100_000,
    "announced_on": "2026-05-18",
    "description": (
        "Developer-tools company. $3.1M seed raised 3 days ago. "
        "Team of 9. Founder publicly asked for B2B outbound advice on LinkedIn yesterday."
    ),
    "location": "New York, NY, United States",
    "headcount": "9",
    "linkedin_url": "https://linkedin.com/company/northlane",
}

DISQUALIFIED_SIGNAL = {
    "source": "demo",
    "company_name": "Fable Commerce",
    "founder_name": "Sophie Reyes",
    "website": "https://fablecommerce.com",
    "funding_stage": "pre_seed",
    "amount_usd": 850_000,
    "announced_on": "2026-05-15",
    "description": "Consumer B2C marketplace. Pre-revenue, still building product.",
    "location": "London, United Kingdom",
    "headcount": "4",
    "linkedin_url": None,
}

MOCK_HIGH_SCORE_RESPONSE = """{
  "score": 88,
  "pass": true,
  "dimension_scores": {
    "timing_trigger_present": 22,
    "funding_stage_match": 20,
    "raise_recency_match": 15,
    "business_model_match": 13,
    "headcount_match": 8,
    "execution_gap_identifiable": 8,
    "geography_match": 5
  },
  "disqualifiers_triggered": [],
  "gap_hypothesis": "Early-stage B2B SaaS founder with a technical product and no outbound motion.",
  "outreach_hook": "Saw your ask about outbound for a technical product — that is exactly the gap Zeutara closes for seed-stage B2B founders.",
  "confidence": "high",
  "reasoning": "Strong timing trigger, recent seed raise, B2B model, small team, no disqualifiers."
}"""

MOCK_DISQUALIFIED_RESPONSE = """{
  "score": 18,
  "pass": false,
  "dimension_scores": {
    "timing_trigger_present": 0,
    "funding_stage_match": 10,
    "raise_recency_match": 10,
    "business_model_match": 0,
    "headcount_match": 8,
    "execution_gap_identifiable": 0,
    "geography_match": 5
  },
  "disqualifiers_triggered": ["consumer app or B2C model", "pre-revenue and still building product (no GTM yet)"],
  "gap_hypothesis": "No identifiable execution gap — still in product build phase.",
  "outreach_hook": "",
  "confidence": "high",
  "reasoning": "B2C consumer app, pre-revenue. Two hard disqualifiers triggered. Score capped at 20."
}"""


# ── Tests ──────────────────────────────────────────────────────────────────

class TestPromptBuilding:
    def test_user_prompt_contains_company_name(self):
        prompt = _build_user_prompt(STRONG_SIGNAL)
        assert "Northlane" in prompt

    def test_user_prompt_contains_funding_info(self):
        prompt = _build_user_prompt(STRONG_SIGNAL)
        assert "3,100,000" in prompt or "seed" in prompt.lower()

    def test_user_prompt_contains_description(self):
        prompt = _build_user_prompt(STRONG_SIGNAL)
        assert "outbound" in prompt.lower()

    def test_system_prompt_contains_icp(self):
        prompt = _build_system_prompt()
        assert "Zeutara" in prompt
        assert "disqualifier" in prompt.lower()
        assert "score" in prompt.lower()

    def test_system_prompt_contains_rubric(self):
        prompt = _build_system_prompt()
        assert "timing_trigger_present" in prompt


class TestScoring:
    def _mock_anthropic(self, response_text):
        mock_content = MagicMock()
        mock_content.text = response_text
        mock_response = MagicMock()
        mock_response.content = [mock_content]
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response
        return mock_client

    def test_high_score_founder_passes(self):
        with patch("scorer._get_client", return_value=self._mock_anthropic(MOCK_HIGH_SCORE_RESPONSE)):
            result = score_signal(STRONG_SIGNAL, threshold=65)
        assert result["score"] == 88
        assert result["pass"] is True

    def test_disqualified_founder_fails(self):
        with patch("scorer._get_client", return_value=self._mock_anthropic(MOCK_DISQUALIFIED_RESPONSE)):
            result = score_signal(DISQUALIFIED_SIGNAL, threshold=65)
        assert result["score"] < 65
        assert result["pass"] is False
        assert len(result["disqualifiers_triggered"]) > 0

    def test_threshold_override(self):
        with patch("scorer._get_client", return_value=self._mock_anthropic(MOCK_HIGH_SCORE_RESPONSE)):
            result = score_signal(STRONG_SIGNAL, threshold=90)
        # Score is 88, threshold is 90 — should fail
        assert result["pass"] is False
        assert result["threshold_used"] == 90

    def test_output_has_required_keys(self):
        with patch("scorer._get_client", return_value=self._mock_anthropic(MOCK_HIGH_SCORE_RESPONSE)):
            result = score_signal(STRONG_SIGNAL)
        required_keys = [
            "score", "pass", "dimension_scores", "disqualifiers_triggered",
            "gap_hypothesis", "outreach_hook", "confidence", "reasoning",
            "threshold_used", "company_name", "source"
        ]
        for key in required_keys:
            assert key in result, f"Missing key: {key}"

    def test_original_signal_data_preserved(self):
        with patch("scorer._get_client", return_value=self._mock_anthropic(MOCK_HIGH_SCORE_RESPONSE)):
            result = score_signal(STRONG_SIGNAL)
        assert result["company_name"] == "Northlane"
        assert result["founder_name"] == "Akira Tanaka"
        assert result["amount_usd"] == 3_100_000

    def test_json_parse_error_handled_gracefully(self):
        bad_response = "This is not JSON"
        with patch("scorer._get_client", return_value=self._mock_anthropic(bad_response)):
            result = score_signal(STRONG_SIGNAL)
        assert result["score"] == 0
        assert result["pass"] is False
        assert result["confidence"] == "low"


class TestICPConfig:
    def test_rubric_sums_to_100(self):
        total = sum(v for k, v in ICP["scoring_rubric"].items() if not k.startswith("#"))
        assert total == 100, f"Rubric sums to {total}, expected 100"

    def test_pass_threshold_in_range(self):
        assert 0 < ICP["pass_threshold"] < 100

    def test_disqualifiers_nonempty(self):
        assert len(ICP["disqualifiers"]) > 0

    def test_positive_signals_present(self):
        assert "funding_stage" in ICP["positive_signals"]
        assert "execution_gaps" in ICP["positive_signals"]
