"""Runs the 40 official requests against a running Twiggy Genie, over its public HTTP API.

    python3 evaluations/run_evals.py --base-url http://localhost:8000

Each request gets a fresh user from POST /api/eval/token. A scripted user then answers Genie: it
picks the first option when Genie offers some, and says "yes" to every step of a preview. Results
are graded by the rules in grading.py and written to evaluations/results/. Standard library only.
"""

from __future__ import annotations

import argparse
import collections
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grading import Catalogue, Grade, Turn, grade

ROOT = Path(__file__).resolve().parent.parent
MAX_TURNS = 7
PICK = "The first one, please."


class User:
    """A fresh account and one conversation."""

    def __init__(self, base_url: str, profile: dict[str, Any]) -> None:
        self._base = base_url.rstrip("/")
        self._token = ""
        self._token = self._json("POST", "/api/eval/token", profile)["token"]
        self._chat = f"/api/v1/genie/conversations/{uuid.uuid4()}"

    def _open(self, method: str, path: str, body: Any = None) -> Any:
        request = urllib.request.Request(
            self._base + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._token}"},
        )
        return urllib.request.urlopen(request, timeout=180)

    def _json(self, method: str, path: str, body: Any = None) -> Any:
        with self._open(method, path, body) as response:
            return json.load(response)

    def say(self, text: str) -> Turn:
        turn = Turn(said=text)
        began = time.monotonic()
        with self._open("POST", self._chat, {"type": "message", "text": text}) as response:
            for line in response:
                if line.startswith(b"data: "):
                    self._apply(turn, json.loads(line[6:]))
        turn.seconds = time.monotonic() - began - turn.waited_seconds
        turn.cart = self._json("GET", "/api/v1/cart")["items"]
        turn.orders = self._json("GET", "/api/v1/orders")
        return turn

    @staticmethod
    def _apply(turn: Turn, event: dict[str, Any]) -> None:
        match event["type"]:
            case "text":
                turn.reply += ("\n" if event.get("new") and turn.reply else "") + event["text"]
            case "tool" if event["state"] != "running" and not event.get("waiting"):
                turn.tools.append(event["label"])
            case "preview":
                turn.pending = event["pending"]
            case "usage":
                turn.model_calls += event["model_calls"]
                turn.models += [event["model"]] if event["model"] else []
                turn.input_tokens += event["input_tokens"]
                turn.output_tokens += event["output_tokens"]
                turn.waited_seconds += event["waited_seconds"]
            case "error":
                turn.error = f"{event['code']}: {event['message']}"


def converse(user: User, intent: dict[str, Any], catalogue: Catalogue) -> list[Turn]:
    turns = [user.say(intent["text"])]
    if {"asks_clarifying_question", "no_order"} & set(intent["expect"]):
        return turns
    picked = False
    while len(turns) < MAX_TURNS and not turns[-1].error and not turns[-1].orders:
        last = turns[-1]
        if last.pending:
            turns.append(user.say("yes"))
        elif not picked and catalogue.names_in(last.reply, intent["text"]):
            picked = True
            turns.append(user.say(PICK))
        else:
            break
    return turns


def summarise(grades: list[Grade], prices: tuple[float, float]) -> dict[str, Any]:
    turns = [turn for result in grades for turn in result.turns]
    thinking = sorted(turn.seconds for turn in turns if turn.model_calls)
    possible = [result for result in grades if result.outcome != "impossible"]
    tokens_in = sum(turn.input_tokens for turn in turns)
    tokens_out = sum(turn.output_tokens for turn in turns)
    cost = (tokens_in * prices[0] + tokens_out * prices[1]) / 1_000_000
    return {
        "requests": len(grades),
        "model_calls": dict(collections.Counter(name for turn in turns for name in turn.models)),
        "passed": sum(result.outcome == "passed" for result in grades),
        "failed": sum(result.outcome == "failed" for result in grades),
        "impossible_but_handled": len(grades) - len(possible),
        "constraint_violations": sum(len(result.violations) for result in grades),
        "orders_placed": sum(bool(result.turns[-1].orders) for result in grades),
        "average_tool_calls": round(sum(len(turn.tools) for turn in turns) / len(grades), 2),
        "average_model_calls": round(sum(turn.model_calls for turn in turns) / len(grades), 2),
        "reply_seconds_median": round(statistics.median(thinking), 1) if thinking else None,
        "reply_seconds_p95": round(thinking[int(0.95 * (len(thinking) - 1))], 1)
        if thinking
        else None,
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "cost_usd_total": round(cost, 4),
        "cost_usd_per_request": round(cost / len(grades), 5),
    }


def as_markdown(report: dict[str, Any]) -> str:
    total, lines = report["summary"], []
    calls = ", ".join(f"{n} by `{name}`" for name, n in total["model_calls"].items())
    rows = [
        ("Requests run", total["requests"]),
        ("Passed", total["passed"]),
        ("Failed", total["failed"]),
        ("Impossible as written, handled correctly", total["impossible_but_handled"]),
        ("Constraint violations", total["constraint_violations"]),
        ("Average tool calls per request", total["average_tool_calls"]),
        ("Average model calls per request", total["average_model_calls"]),
        (
            "Reply time, median / 95th percentile",
            f"{total['reply_seconds_median']} s / {total['reply_seconds_p95']} s",
        ),
        ("Model cost per request, at `gemini-3.5-flash-lite` prices", f"${total['cost_usd_per_request']:.5f}"),
    ]
    lines += [f"# Evaluation results, {report['ran_at'][:10]}", ""]
    lines += [f"Model calls: {calls}. Code: `{report['commit']}`.", ""]
    lines += ["| Measure | Result |", "|---|---|", *(f"| {a} | {b} |" for a, b in rows), ""]
    lines += ["| # | Request | Result | Tools | What went wrong |", "|---|---|---|---|---|"]
    for result in report["results"]:
        tools = sum(len(turn["tools"]) for turn in result["turns"])
        wrong = "; ".join([*result["violations"], *result["problems"]])
        lines.append(
            f"| {result['id']} | {result['text']} | {result['outcome']} | {tools} | {wrong} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset", type=Path, default=ROOT / "twiggy_genie_v1")
    parser.add_argument("--suite", choices=["official", "adversarial"], default="official")
    parser.add_argument("--ids", help="only these requests, such as 1,5,20")
    parser.add_argument("--out", type=Path, default=ROOT / "evaluations" / "results")
    parser.add_argument("--name", help="file name of the report, by default the name of the suite")
    parser.add_argument("--workers", type=int, default=2, help="conversations at a time")
    parser.add_argument("--commit", default="unknown", help="label for the report")
    parser.add_argument("--input-price", type=float, default=0.30, help="USD per million tokens")
    parser.add_argument("--output-price", type=float, default=2.50, help="USD per million tokens")
    args = parser.parse_args()

    def load(name: str) -> Any:
        return json.loads((args.dataset / name).read_text(encoding="utf-8"))

    catalogue = Catalogue(load("restaurants.json"), load("dishes.json"))
    analysis = json.loads((ROOT / "reports" / "intent_analysis.json").read_text(encoding="utf-8"))
    conflicts = {
        intent["id"]
        for intent in analysis["intents"]
        if any(text.startswith("CONFLICT") for text in intent["potential_dataset_conflicts"])
    }
    wanted = {int(number) for number in args.ids.split(",")} if args.ids else None

    def run(intent: dict[str, Any]) -> Grade:
        try:
            turns = converse(User(args.base_url, intent["profile"]), intent, catalogue)
        except (urllib.error.URLError, TimeoutError) as error:
            turns = [Turn(said=intent["text"], error=f"request failed: {error}")]
        result = grade(
            intent,
            turns,
            catalogue,
            impossible=args.suite == "official" and intent["id"] in conflicts,
        )
        wrong = "; ".join([*result.violations, *result.problems])
        print(f"{result.id:>2} {result.outcome:<10} {result.text[:60]:<60} {wrong}", flush=True)
        return result

    adversarial = json.loads((ROOT / "evaluations" / "adversarial.json").read_text("utf-8"))
    suite = load("intents.json") if args.suite == "official" else adversarial
    intents = [intent for intent in suite if not wanted or intent["id"] in wanted]
    with ThreadPoolExecutor(args.workers) as pool:
        grades = list(pool.map(run, intents))

    report = {
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": args.commit,
        "prices_usd_per_million": {"input": args.input_price, "output": args.output_price},
        "summary": summarise(grades, (args.input_price, args.output_price)),
        "results": [result.as_dict() for result in grades],
    }
    name = args.name or args.suite
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{name}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    (args.out / f"{name}.md").write_text(as_markdown(report), encoding="utf-8")
    print(json.dumps(report["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
