"""Chat with Pawli in the terminal, fully offline, with no web server.

    python cli.py

Type a question and press Enter. Type "why" after an answer to see the
reasoning, "trace" to see the full reasoning trace as JSON, and "quit" to exit.
Nothing is written to the database in this mode.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from uuid import uuid4

PHASE2_DIR = Path(__file__).resolve().parent
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

from chatbot import PawConnectChatbot


def main() -> None:
    bot = PawConnectChatbot()
    session_id = str(uuid4())
    last_trace = None
    print("Pawli (offline rule-based guide). Type 'help' for ideas, 'trace' for the last reasoning trace, 'quit' to exit.\n")
    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text.lower() in {"quit", "exit", "q"}:
            break
        if text.lower() == "trace":
            print(json.dumps(last_trace, indent=2, default=str) if last_trace else "No answer yet.")
            continue
        result = bot.answer(session_id, text)
        last_trace = result.trace.to_dict()
        print("\nPawli: " + result.reply.replace("\n", "\n       "))
        if result.quick_replies:
            print("       [" + " / ".join(result.quick_replies) + "]")
        print()
    print("Goodbye!")


if __name__ == "__main__":
    main()
