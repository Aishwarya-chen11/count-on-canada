"""Work out the right answers with SQL written by hand, and check answers against them.

  python -m eval.score            # show the correct answers, no AI needed
  python -m eval.score --live     # run the real model (needs ANTHROPIC_API_KEY, costs money)
"""
import argparse
import json
import re
from pathlib import Path

from count_on_canada.agent import ask
from count_on_canada.data import Prices

HERE = Path(__file__).parent


def read(name: str) -> list[dict]:
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines()]


def truth(item: dict, prices: Prices) -> list:
    if "gold_sql" in item:
        return prices.query(item["gold_sql"])["rows"][0]

    def lookup(match: re.Match) -> str:
        name = "All items" if match[1] == "ca" else match[1]
        return f"(SELECT cpi FROM prices WHERE place='Canada' AND item='{name}' AND month='{match[2]}')"

    return [prices.query("SELECT " + re.sub(r"\{([^:}]+):([^}]+)\}", lookup, g))["rows"][0][0] for g in item["gold"]]


def matches(expected: list, result: dict | None) -> bool:
    """Every expected value must appear in the rows. A fall may be shown as negative."""
    cells = [c for row in (result or {"rows": []})["rows"] for c in row]
    near = lambda e: any(isinstance(c, (int, float)) and abs(abs(c) - abs(e)) < 0.051 for c in cells)
    return all(near(e) if isinstance(e, (int, float)) else e in cells for e in expected)


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--live", action="store_true")
    live = args.parse_args().live
    prices = Prices()
    questions = [{**q, "truth": truth(q, prices)} for q in read("questions.jsonl")]
    if not live:
        for q in questions:
            print(f"{q['truth']}  {q['q']}")
        return
    from count_on_canada.llm import Claude

    llm = Claude()
    right = sum(matches(q["truth"], ask(q["q"], prices, llm)["result"]) for q in questions)
    traps = read("traps.jsonl")
    refused = sum(not ask(t["q"], prices, llm)["known"] for t in traps)
    print(f"Right numbers: {right} of {len(questions)}. Trick questions refused: {refused} of {len(traps)}.")


if __name__ == "__main__":
    main()
