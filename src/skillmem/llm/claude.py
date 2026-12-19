"""Claude through the Anthropic API.

These models reject temperature, top_p and top_k, so the code never sends them.
"""
import functools
import os
import time

import anthropic

from skillmem import config
from skillmem.llm import usage
from skillmem.llm.reply import ModelUnavailable, Reply

FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Messages for the user. Without a key the SDK only fails when a request is
# sent, with a vague TypeError, so the key is checked first.
KEY_MISSING = "The Claude API key is not set. Set ANTHROPIC_API_KEY, then start the app again."
KEY_REFUSED = "The Claude API refused the API key. Make sure that ANTHROPIC_API_KEY is correct."
OFFLINE = ("The laptop cannot reach the Claude API. Make sure that the laptop is online. "
           "Then send your message again.")
SPEND_LIMIT = ("The spend limit of the Claude account is used up. Select the local model, "
               "or change the limit in the Claude Console.")
BUSY = "The Claude API is busy. Wait a minute, then send your message again."
REFUSED = ("The Claude API did not accept the request (error {status}). Select the local model, "
           "or try again later.")
# These mean the account's spend limit stopped the request, not a fault in it.
SPEND_LIMIT_ERRORS = (anthropic.EnforcedSpendLimitReachedError, anthropic.ContractSpendLimitReachedError,
                      anthropic.PaymentRequiredError)


@functools.lru_cache(maxsize=1)
def _client():
    config.load_config()   # loads .env, so the SDK finds ANTHROPIC_API_KEY
    return anthropic.Anthropic()


def generate(system: str, messages: list[dict], *, purpose: str, model: str, max_tokens: int,
             effort: str, json_schema: dict | None = None, fallbacks: str | None = None) -> Reply:
    usage.check_budget()
    config.load_config()   # loads .env, if there is one
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        raise ModelUnavailable(KEY_MISSING)
    output_config = {"effort": effort}
    if json_schema is not None:
        # The API guarantees a reply that matches the schema.
        output_config["format"] = {"type": "json_schema", "schema": json_schema}
    kwargs = {"model": model, "max_tokens": max_tokens, "system": system,
              "messages": messages, "output_config": output_config}

    start = time.perf_counter()
    try:
        if fallbacks:
            # If the model declines on policy grounds, the API runs the same
            # request on another model inside the same call.
            response = _client().beta.messages.create(**kwargs, betas=[FALLBACK_BETA], fallbacks=fallbacks)
        else:
            response = _client().messages.create(**kwargs)
    # The SDK has already retried busy and server errors before it raises them.
    # The order matters: the spend-limit errors are kinds of RateLimitError.
    except anthropic.AuthenticationError as error:
        raise ModelUnavailable(KEY_REFUSED) from error
    except SPEND_LIMIT_ERRORS as error:
        raise ModelUnavailable(SPEND_LIMIT) from error
    except (anthropic.RateLimitError, anthropic.InternalServerError) as error:
        raise ModelUnavailable(BUSY) from error
    except anthropic.APIStatusError as error:
        raise ModelUnavailable(REFUSED.format(status=error.status_code)) from error
    except anthropic.APIConnectionError as error:
        raise ModelUnavailable(OFFLINE) from error
    # Replies also hold thinking blocks; only text blocks are the answer.
    text = "".join(block.text for block in response.content if block.type == "text")
    reply = Reply(text, response.model, response.usage.input_tokens, response.usage.output_tokens,
                  time.perf_counter() - start, response.stop_reason or "")
    usage.record(reply, "claude", purpose)
    return reply
