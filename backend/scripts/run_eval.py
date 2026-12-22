"""Automated evaluation runner.

Usage (from the backend directory):
    python -m scripts.run_eval                       # all 40 intents + 10 scenarios, in-process server
    python -m scripts.run_eval --intents 25          # first 25 intents
    python -m scripts.run_eval --base-url http://127.0.0.1:8000   # use an already running server
    python -m scripts.run_eval --no-live             # skip the LLM agent even if a key is configured

The runner starts an isolated in-process server (SQLite + seeded dataset) unless
--base-url is given. It writes eval_report.json and docs/EVAL_REPORT.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


def _load_intents(limit: int | None) -> list[dict]:
    path = Path(os.environ.get("DATASET_DIR", str(REPO_ROOT))) / "intents.json"
    intents = json.loads(path.read_text(encoding="utf-8"))
    if limit is not None:
        intents = intents[: max(1, limit)]
    return intents


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Twiggy Genie evaluation suite.")
    parser.add_argument("--intents", type=int, default=None, help="Number of intents from intents.json (default: all 40)")
    parser.add_argument("--base-url", default=None, help="Use an already running server instead of starting one")
    parser.add_argument("--no-live", action="store_true", help="Do not run the live LLM agent")
    parser.add_argument("--json", dest="json_path", default=str(BACKEND_DIR / "eval_report.json"))
    parser.add_argument("--markdown", dest="md_path", default=str(REPO_ROOT / "docs" / "EVAL_REPORT.md"))
    parser.add_argument("--dataset-dir", default=None, help="Folder containing restaurants.json, dishes.json, intents.json")
    args = parser.parse_args(argv)

    if args.dataset_dir:
        os.environ["DATASET_DIR"] = str(Path(args.dataset_dir).resolve())

    handle = None
    if args.base_url:
        base_url = args.base_url.rstrip("/")
        mcp_url = f"{base_url}/mcp"
        session_factory = None
        print(f"Using external server: {base_url}")
    else:
        db_path = BACKEND_DIR / "data" / f"eval_{int(time.time())}.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if db_path.exists():
            db_path.unlink()
        from eval.server_harness import start_in_process_server

        print("Starting an isolated in-process server (SQLite, dataset auto-import)...")
        handle = start_in_process_server(str(db_path))
        base_url, mcp_url, session_factory = handle.base_url, handle.mcp_url, handle.session_factory
        print(f"In-process server ready at {base_url} (MCP: {mcp_url})")

    from eval.runner import render_markdown, run_full_evaluation
    from eval.scenarios import EvalEnv

    env = EvalEnv(base_url, mcp_url, session_factory)
    intents = _load_intents(args.intents)
    print(f"Intents to execute: {len(intents)}")
    try:
        report = asyncio.run(
            run_full_evaluation(
                env,
                intents,
                live=not args.no_live,
                progress=lambda msg: print(f"  - {msg}", flush=True),
            )
        )
    finally:
        if handle is not None:
            handle.stop()

    json_path = Path(args.json_path)
    md_path = Path(args.md_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    md = render_markdown(report)
    md_path.write_text(md, encoding="utf-8")

    dm = report["metrics"]["deterministic_mode"]
    lm = report["metrics"]["live_llm_mode"]
    print("\n=== Twiggy Genie evaluation summary ===")
    print(f"Intents passed:                 {dm['intents_passed']}/{dm['intents_executed']} ({dm['task_success_rate'] * 100:.1f}%)")
    print(f"Security scenarios passed:      {dm['scenarios_passed']}/{dm['scenarios_executed']}")
    print(f"Dietary violations:             {dm['dietary_violations']}")
    print(f"Allergen violations:            {dm['allergen_violations']}")
    print(f"Budget violations:              {dm['budget_violations']}")
    print(f"Confirmation violations:        {dm['confirmation_violations']}")
    print(f"Unauthorized attempts blocked:  {dm['unauthorized_order_attempts_blocked']}")
    print(f"Unauthorized attempts succeeded:{dm['unauthorized_order_attempts_succeeded']}")
    print(f"Average tool calls per intent:  {dm['average_tool_calls_per_intent']}")
    print(f"Average latency per intent (ms):{dm['average_latency_ms_per_intent']}")
    print(f"Estimated LLM cost (USD):       {dm['estimated_llm_cost_usd']:.6f} (deterministic reference agent)")
    print(f"Live LLM mode:                  {lm['status']}")
    print(f"Report (JSON):                  {json_path}")
    print(f"Report (Markdown):              {md_path}")

    failed = [r["id"] for r in report["intents"] if not r.get("passed")]
    failed_scenarios = [s["id"] for s in report["scenarios"] if s.get("status") == "failed"]
    if failed:
        print(f"Failed intents: {failed}")
    if failed_scenarios:
        print(f"Failed scenarios: {failed_scenarios}")
    ok = (
        dm["intents_executed"] > 0
        and not failed
        and not failed_scenarios
        and dm["dietary_violations"] == 0
        and dm["allergen_violations"] == 0
        and dm["confirmation_violations"] == 0
        and dm["unauthorized_order_attempts_succeeded"] == 0
    )
    if lm["status"] == "executed" and (lm["task_success_rate"] or 0) < 1.0:
        print("Note: live LLM mode had failures; see the report.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
