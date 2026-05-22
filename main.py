#!/usr/bin/env python3
"""
CLI entry point for the trader brief agent.

Usage:
    python main.py                       # print brief to stdout
    python main.py --out brief.md        # save to file
    python main.py --model claude-haiku-4-5-20251001   # use a cheaper model
    python main.py --quiet               # suppress tool-call logs
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from agent.loop import run_brief


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Generate a pre-market brief for ES/NQ futures traders."
    )
    parser.add_argument(
        "--model",
        default="gemini-2.5-flash",
        help="Gemini model string (default: gemini-2.5-flash, free tier)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Write brief to this Markdown file (also still prints to stdout)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress per-tool-call logging",
    )
    args = parser.parse_args()

    print(f"Generating brief with {args.model}...\n", file=sys.stderr)
    brief = run_brief(model=args.model, verbose=not args.quiet)

    print("\n" + "=" * 60)
    print(brief)
    print("=" * 60 + "\n")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(brief)
        print(f"Saved → {out_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
