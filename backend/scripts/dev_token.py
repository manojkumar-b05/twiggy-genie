"""Create a fresh local test token.

Usage (from the backend directory), with the API running:
    python -m scripts.dev_token --diet veg --allergens peanut --city Chennai --budget 500

Calls POST {API_BASE}/api/eval/token and prints the raw token. The token is
stored only as a hash on the server.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import httpx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Get a Twiggy Genie bearer token for local testing.")
    parser.add_argument("--base-url", default=os.environ.get("API_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--diet", default="veg", help="veg | jain | eggetarian | nonveg")
    parser.add_argument("--allergens", default="", help="Comma-separated, e.g. peanut,gluten")
    parser.add_argument("--city", default="Chennai")
    parser.add_argument("--budget", type=float, default=None)
    parser.add_argument("--address", default=None)
    args = parser.parse_args(argv)

    payload = {
        "diet": args.diet,
        "allergens": [a.strip() for a in args.allergens.split(",") if a.strip()],
        "city": args.city,
        "budget": args.budget,
        "address": args.address,
    }
    try:
        response = httpx.post(f"{args.base_url.rstrip('/')}/api/eval/token", json=payload, timeout=15)
    except httpx.HTTPError as exc:
        print(f"ERROR: cannot reach {args.base_url}: {exc}", file=sys.stderr)
        return 1
    if response.status_code >= 400:
        print(f"ERROR {response.status_code}: {response.text}", file=sys.stderr)
        return 1
    data = response.json()
    print("Bearer token (shown once, do not commit or share):")
    print(data["token"])
    print("\nProfile:", json.dumps(data["profile"], indent=2), file=sys.stderr)
    print("\nTry it:", file=sys.stderr)
    print(
        f'  curl -s -X POST {args.base_url.rstrip("/")}/mcp -H "Authorization: Bearer {data["token"]}" '
        '-H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" '
        "-d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}'",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
