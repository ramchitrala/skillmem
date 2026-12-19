"""One entry point for every model call.

`purpose` is "answer", "instant" or "extract". It picks the model and its
settings, and it is written to the usage log for the cost measure.
"""
from skillmem import config
from skillmem.llm import claude, local
from skillmem.llm.reply import Reply

# The memory steps return short JSON, so the local model needs fewer tokens.
LOCAL_MEMORY_MAX_TOKENS = 2048


def generate(backend: str, purpose: str, system: str, messages: list[dict],
             json_schema: dict | None = None) -> Reply:
    cfg = config.load_config()
    if backend == "local":
        max_tokens = cfg["ollama"]["answer_max_tokens"] if purpose == "answer" else LOCAL_MEMORY_MAX_TOKENS
        return local.generate(system, messages, purpose=purpose, max_tokens=max_tokens,
                              json_schema=json_schema)
    if backend == "claude":
        c = cfg["claude"]
        if purpose == "answer":
            return claude.generate(system, messages, purpose=purpose, model=cfg["models"]["claude_answer"],
                                   max_tokens=c["answer_max_tokens"], effort=c["answer_effort"],
                                   json_schema=json_schema, fallbacks=c["answer_fallbacks"])
        return claude.generate(system, messages, purpose=purpose, model=cfg["models"]["memory"],
                               max_tokens=c["memory_max_tokens"], effort=c["memory_effort"],
                               json_schema=json_schema)
    raise ValueError(f"Unknown backend: {backend!r}. Use 'local' or 'claude'.")
