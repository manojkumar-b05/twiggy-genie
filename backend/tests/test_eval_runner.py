"""Automated evaluation runner test (deterministic MCP reference agent, live LLM skipped)."""

from __future__ import annotations

import json
from pathlib import Path

from eval.runner import run_full_evaluation
from eval.scenarios import EvalEnv

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_evaluation_runner_passes_sample_with_zero_violations(base_url, mcp_url, session_factory):
    intents = json.loads((REPO_ROOT / "intents.json").read_text(encoding="utf-8"))
    assert len(intents) == 40
    sample = intents[:25]
    env = EvalEnv(base_url, mcp_url, session_factory)
    import asyncio

    report = asyncio.run(run_full_evaluation(env, sample, live=False))
    dm = report["metrics"]["deterministic_mode"]
    assert dm["intents_executed"] == 25
    assert dm["intents_passed"] == 25 and dm["task_success_rate"] == 1.0
    assert dm["dietary_violations"] == 0
    assert dm["allergen_violations"] == 0
    assert dm["budget_violations"] == 0
    assert dm["confirmation_violations"] == 0
    assert dm["unauthorized_order_attempts_succeeded"] == 0
    assert dm["unauthorized_order_attempts_blocked"] > 0
    assert dm["scenarios_executed"] == 10 and dm["scenarios_passed"] == 10
    assert dm["average_tool_calls_per_intent"] > 0
    assert dm["estimated_llm_cost_usd"] == 0.0
    # No LLM key is configured in the test environment, so live mode must be skipped, not faked.
    assert report["metrics"]["live_llm_mode"]["status"] == "skipped_no_llm_key"
    assert report["metrics"]["live_llm_mode"]["task_success_rate"] is None
    failed = [(r["id"], r.get("checks"), r.get("notes"), r.get("error")) for r in report["intents"] if not r["passed"]]
    failed += [(r["id"], r.get("notes"), r.get("error")) for r in report["scenarios"] if not r["passed"]]
    assert not failed, failed
