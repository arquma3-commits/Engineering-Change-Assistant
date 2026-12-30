"""Tests for the summary step. The LLM is replaced by a fake client, so these tests cost nothing
and give the same result every time. One live test runs only with RUN_LIVE_TESTS=1."""
import json
import os
from types import SimpleNamespace

import pandas as pd
import pytest

from eca.bom import Bom
from eca.summary import (BOM_SOURCE, MODEL, SCHEMA, SummaryError, build_prompt, check_items,
                         is_low_detail, summarize)

REQUEST = dict(title="Seal leaks when hot", description="O-ring leaks above 100 C.", part_id="", part_name="")
MATCHES = [
    dict(cr_id="CR-0001", title="Seal leaking at high temperature", description="NBR seal hardens and leaks above 100 C.",
         status="Implemented", outcome_notes="Changed seal material from NBR to FKM."),
    dict(cr_id="CR-0002", title="Check seal", description="Needs update.", status="Open", outcome_notes=""),
]


class FakeClient:
    """Mimics client.beta.messages.create and records what was sent."""

    def __init__(self, payload, stop_reason="end_turn"):
        self.calls = []
        self.response = SimpleNamespace(
            stop_reason=stop_reason, model=MODEL,
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=json.dumps(payload))],
            usage=SimpleNamespace(input_tokens=3000, output_tokens=500))
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def small_impact():
    parts = pd.DataFrame({"part_id": ["P", "A", "C"], "name": ["Pump", "Housing Assy", "Seal"],
                          "type": ["product", "assembly", "component"], "lifecycle_state": "Released"})
    bom = pd.DataFrame([("P", "A"), ("A", "C")], columns=["parent_id", "child_id"])
    return Bom(parts, bom).where_used("C")


# --- Low detail rule ---

def test_low_detail():
    assert is_low_detail("Needs update.")
    assert is_low_detail("")
    assert not is_low_detail("NBR seal hardens and leaks above 100 C during the hot test run.")


# --- Prompt ---

def test_prompt_contains_all_matches_and_detail_flags():
    prompt = build_prompt(REQUEST, MATCHES, None)
    assert 'id="CR-0001"' in prompt and 'id="CR-0002"' in prompt
    assert 'id="CR-0002" status="Open" detail="low"' in prompt
    assert "Changed seal material from NBR to FKM." in prompt


def test_prompt_without_part_says_impact_unknown():
    assert "BOM impact is unknown" in build_prompt(REQUEST, MATCHES, None)


def test_prompt_with_impact_lists_products():
    prompt = build_prompt({**REQUEST, "part_id": "C", "part_name": "Seal"}, MATCHES, small_impact())
    assert "Part: C Seal" in prompt
    assert "Affected products: P Pump" in prompt
    assert "Affected assemblies: 1" in prompt


def test_prompt_with_no_matches():
    assert "<past_requests>\n</past_requests>" in build_prompt(REQUEST, [], None)


# --- Citation check ---

def test_valid_citations_pass():
    [item] = check_items([{"text": "FKM fixed it.", "cited_ids": ["CR-0001", BOM_SOURCE]}], {"CR-0001", BOM_SOURCE})
    assert item.problem == ""


def test_unknown_citation_is_flagged():
    [item] = check_items([{"text": "x", "cited_ids": ["CR-0001", "CR-9999"]}], {"CR-0001"})
    assert "CR-9999" in item.problem


def test_missing_citation_is_flagged():
    [item] = check_items([{"text": "x", "cited_ids": []}], {"CR-0001"})
    assert item.problem == "no citation"


def test_repeated_citations_are_listed_once():
    [item] = check_items([{"text": "x", "cited_ids": ["CR-0001", "CR-0001"]}], {"CR-0001"})
    assert item.cited_ids == ["CR-0001"]


# --- summarize() with a fake client ---

def test_summarize_checks_citations_and_reports_cost():
    payload = {"statements": [{"text": "Changing NBR to FKM fixed hot leaks.", "cited_ids": ["CR-0001"]}],
               "risks": [{"text": "Made-up risk.", "cited_ids": ["CR-0077"]}]}
    client = FakeClient(payload)
    summary = summarize(REQUEST, MATCHES, None, client=client)

    assert summary.statements[0].problem == ""
    assert len(summary.unsupported) == 1
    assert summary.cost_usd == pytest.approx(0.022)  # 3000 * $4/M + 500 * $20/M

    sent = client.calls[0]
    assert sent["model"] == MODEL
    assert sent["output_config"]["format"]["schema"] == SCHEMA
    assert "CR-0001" in sent["messages"][0]["content"]


def test_summarize_raises_on_refusal():
    with pytest.raises(SummaryError):
        summarize(REQUEST, MATCHES, None, client=FakeClient({}, stop_reason="refusal"))


# --- Live test (costs a few cents, so opt-in) ---

@pytest.mark.skipif(os.environ.get("RUN_LIVE_TESTS") != "1", reason="set RUN_LIVE_TESTS=1 to call the real API")
def test_live_summary():
    from dotenv import load_dotenv
    load_dotenv()
    summary = summarize(REQUEST, MATCHES, None)
    assert summary.statements
    assert all(item.cited_ids for item in summary.statements + summary.risks if not item.problem)
