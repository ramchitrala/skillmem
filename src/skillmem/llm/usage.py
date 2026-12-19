"""Usage log and API budget.

Every model call adds one line to logs/usage.jsonl: tokens, seconds and cost.
The study's cost measure reads this log, and the budget check reads it
before every paid call. The cost of a call is known only afterwards, so the
last call can pass the cap by its own cost (up to about US$0.17).
"""
import json
import time

from skillmem import config
from skillmem.llm.reply import Reply


class BudgetExceeded(Exception):
    """The Claude API budget is used up. The message is written for the user."""


def _log_path():
    return config.logs_dir() / "usage.jsonl"


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = config.load_config()["budget"]["prices_usd_per_mtok"]
    if model in prices:
        price = prices[model]
    else:
        # A model with no listed price (for example a fallback model) is
        # charged at the highest listed rate, so the budget never under-counts.
        price = {"input": max(p["input"] for p in prices.values()),
                 "output": max(p["output"] for p in prices.values())}
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


def record(reply: Reply, backend: str, purpose: str) -> float:
    cost = cost_usd(reply.model, reply.input_tokens, reply.output_tokens) if backend == "claude" else 0.0
    line = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "backend": backend,
            "purpose": purpose, "model": reply.model, "input_tokens": reply.input_tokens,
            "output_tokens": reply.output_tokens, "seconds": round(reply.seconds, 3),
            "cost_usd": cost}
    path = _log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
    return cost


def total_spent_usd() -> float:
    path = _log_path()
    if not path.exists():
        return 0.0
    total = 0.0
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            total += float(json.loads(raw)["cost_usd"])
        except (ValueError, KeyError, TypeError):
            continue   # a damaged line must not stop the budget check
    return total


def check_budget() -> None:
    cap = config.load_config()["budget"]["cap_usd"]
    if total_spent_usd() >= cap:
        raise BudgetExceeded(
            f"The project used all of its US${cap:g} Claude API budget. Select the local model.")
