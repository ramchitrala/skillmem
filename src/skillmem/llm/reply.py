"""What every model call returns, whichever model answered."""
from dataclasses import dataclass


@dataclass
class Reply:
    text: str
    model: str            # the model that actually answered (a fallback can differ)
    input_tokens: int
    output_tokens: int
    seconds: float
    stop_reason: str      # e.g. "end_turn", "refusal", "stop", "length"


class ModelUnavailable(Exception):
    """A model cannot be reached. The message is written for the user."""
