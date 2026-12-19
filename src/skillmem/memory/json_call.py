"""A memory-model call that must return a JSON object.

Small models sometimes break the format, so a bad reply gets one retry.
After a second bad reply the caller gets None and skips the step.
"""
import json
import re
from typing import Callable

from skillmem import config, llm

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def _parse(text: str):
    text = text.strip()
    fence = _FENCE.match(text)   # some models wrap JSON in a Markdown code fence
    return json.loads(fence.group(1) if fence else text)


def call_json(purpose: str, system: str, user: str, schema: dict,
              is_valid: Callable[[dict], bool]) -> dict | None:
    backend = config.load_config()["models"]["memory_backend"]
    for _ in range(2):   # the first try and one retry
        reply = llm.generate(backend, purpose, system, [{"role": "user", "content": user}],
                             json_schema=schema)
        try:
            value = _parse(reply.text)
        except ValueError:   # json.JSONDecodeError is a ValueError
            continue
        if isinstance(value, dict) and is_valid(value):
            return value
    return None
