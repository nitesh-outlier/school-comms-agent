"""Run extraction on the 5 built-in samples and print item counts and types.

Usage: python tests/test_extract.py
Needs ANTHROPIC_API_KEY in the environment.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent import extract, intake, plan  # noqa: E402
from samples import SAMPLES  # noqa: E402


def main():
    total = 0
    for name, text in SAMPLES.items():
        state = {"text": text, "trace": []}
        state.update(intake(state))
        state.update(extract(state))
        state.update(plan(state))
        items = state["items"]
        total += len(items)
        print(f"\n{name}: {len(items)} item(s)")
        for it in items:
            flag = " [needs review]" if it["needs_review"] else ""
            print(f"  - {it['type']:14s} {it['title']!r} date={it['date']} "
                  f"time={it['time']} amount={it['amount_inr']} "
                  f"-> {it['proposed_action']} (conf {it['confidence']}){flag}")
    print(f"\nTotal: {total} items across {len(SAMPLES)} samples")


if __name__ == "__main__":
    main()
