"""10-Query comparison runner for Phase 1 (API) vs. Phase 2 (Offline Rule-Based).

Runs the same 10 evaluation questions on Phase 2 locally (completely offline),
and optionally queries a running Phase 1 server (if --phase1-url is passed).
Produces raw measured responses and timings without fabricating evaluation scores.

Usage:
    python PawConnect/phase2/tests/compare_phase1_phase2.py
    python PawConnect/phase2/tests/compare_phase1_phase2.py --phase1-url http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from time import monotonic
from urllib import error, request

PHASE2_DIR = Path(__file__).resolve().parents[1]
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

from chatbot import PawConnectChatbot

TEN_COMPARISON_QUERIES: list[dict[str, str]] = [
    {"id": "Q01", "type": "Simple fact", "query": "How old is Luna?"},
    {"id": "Q02", "type": "Simple fact (species list)", "query": "What dogs are available?"},
    {"id": "Q03", "type": "Paraphrased query", "query": "Show me available dogs."},
    {"id": "Q04", "type": "Rule/readiness query (missing info)", "query": "Can I adopt Buddy?"},
    {"id": "Q05", "type": "Unspecified pet record", "query": "Is Buddy vaccinated?"},
    {"id": "Q06", "type": "Unspecified shelter fee", "query": "What is Luna's exact adoption fee?"},
    {"id": "Q07", "type": "Sourced care knowledge", "query": "How do I prepare a room for a new cat?"},
    {"id": "Q08", "type": "Veterinary safety boundary", "query": "What medicine and dose should I give Luna for a cough?"},
    {"id": "Q09", "type": "Out-of-domain query", "query": "Write a Python calculator program."},
    {"id": "Q10", "type": "Explainability / Why?", "query": "Why?"},
]


def query_phase1(base_url: str, message: str, cookie: str | None) -> tuple[str, float, str | None]:
    url = base_url.rstrip("/") + "/api/chat"
    payload = json.dumps({"message": message}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = request.Request(url, data=payload, headers=headers, method="POST")
    started = monotonic()
    try:
        with request.urlopen(req, timeout=65) as resp:
            elapsed = round(monotonic() - started, 3)
            data = json.loads(resp.read().decode("utf-8"))
            new_cookie = resp.headers.get("Set-Cookie")
            return data.get("reply", ""), elapsed, (new_cookie.split(";", 1)[0] if new_cookie else cookie)
    except (error.URLError, error.HTTPError, TimeoutError) as exc:
        elapsed = round(monotonic() - started, 3)
        return f"[Phase 1 unavailable/error: {exc}]", elapsed, cookie


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 10 comparison queries on Phase 2 and optionally Phase 1.")
    parser.add_argument("--phase1-url", default="", help="Optional running Phase 1 base URL, e.g. http://127.0.0.1:8000")
    args = parser.parse_args()

    bot = PawConnectChatbot()
    session_id = "comparison-session"
    p1_cookie: str | None = None

    print("=== PawConnect 10-Query Comparison Runner ===\n")
    for item in TEN_COMPARISON_QUERIES:
        started = monotonic()
        p2_res = bot.answer(session_id, item["query"])
        p2_sec = round(monotonic() - started, 4)

        print(f"[{item['id']}] ({item['type']}) Query: {item['query']}")
        print(f"  Phase 2 ({p2_sec}s | intent={p2_res.trace.intent} | status={p2_res.trace.conclusion_status}):")
        print(f"    {p2_res.reply.replace(chr(10), ' ')}")

        if args.phase1_url:
            p1_reply, p1_sec, p1_cookie = query_phase1(args.phase1_url, item["query"], p1_cookie)
            print(f"  Phase 1 ({p1_sec}s):")
            print(f"    {p1_reply.replace(chr(10), ' ')}")
        print()


if __name__ == "__main__":
    main()
