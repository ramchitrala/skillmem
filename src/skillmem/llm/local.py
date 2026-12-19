"""Local model through Ollama."""
import time

import ollama

from skillmem import config
from skillmem.llm import usage
from skillmem.llm.reply import ModelUnavailable, Reply

OLLAMA_DOWN = "Ollama is not running. Start the Ollama app. Then send your message again."
MODEL_MISSING = "The local model {model} is not installed. Run this command: ollama pull {model}"
OLLAMA_ERROR = "Ollama returned an error ({status}). Restart the Ollama app, then send your message again."


def _client():
    return ollama.Client(host=config.load_config()["ollama"]["host"])


def generate(system: str, messages: list[dict], *, purpose: str, max_tokens: int,
             json_schema: dict | None = None) -> Reply:
    cfg = config.load_config()
    settings = cfg["ollama"]
    kwargs = {
        "model": cfg["models"]["local"],
        "messages": [{"role": "system", "content": system}, *messages],
        # Ollama's default context window is too small for the documents and
        # history, and it cuts the prompt without telling us.
        "options": {"num_ctx": settings["num_ctx"], "temperature": settings["temperature"],
                    "num_predict": max_tokens},
    }
    if json_schema is not None:
        kwargs["format"] = json_schema   # Ollama then only produces JSON that fits the schema

    start = time.perf_counter()
    try:
        response = _client().chat(**kwargs)
    except ConnectionError as error:
        raise ModelUnavailable(OLLAMA_DOWN) from error
    except ollama.ResponseError as error:
        # Ollama answers 404 when the model was never downloaded.
        if error.status_code == 404:
            raise ModelUnavailable(MODEL_MISSING.format(model=kwargs["model"])) from error
        raise ModelUnavailable(OLLAMA_ERROR.format(status=error.status_code)) from error
    reply = Reply(response.message.content, response.model, response.prompt_eval_count or 0,
                  response.eval_count or 0, time.perf_counter() - start, response.done_reason or "")
    usage.record(reply, "local", purpose)
    return reply
