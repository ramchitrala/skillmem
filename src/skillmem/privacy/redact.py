"""Personal-data removal with Microsoft Presidio. Runs locally.

Every text the memory pipeline sends to the Claude API passes through
redact() first, and apply_patch() refuses any rule in which this finds
personal data. Every Presidio entity type counts except the ones listed in
privacy.ignore_entities (NRP and DATE_TIME match ordinary style words such
as "British English" and "under 2 minutes").
"""
import functools
import re

from skillmem import config

# These ship with Presidio but are off by default.
INDIA_RECOGNIZERS = ("InAadhaarRecognizer", "InPanRecognizer", "InPassportRecognizer",
                     "InVehicleRegistrationRecognizer", "InVoterRecognizer")

# DATE_TIME is ignored (it matches style words), so ages need their own
# detector. A statement such as "I am 34 years old" or "aged 67" is an age.
# A comparison such as "explain like I'm 5 years old" is a style request,
# so "like", "as if" or "pretend" in front of it switches the patterns off.
# Presidio uses the regex package, which allows this look-behind; re does not.
_NOT_A_COMPARISON = r"(?<!\b(?:like|as if|as though|pretend|imagine)\s+(?:that\s+)?)"
_I_AM_NUMBER = _NOT_A_COMPARISON + r"\b(?:I am|I['’]?m)\s+\d{1,3}"
AGE_STATEMENT = _I_AM_NUMBER + r"\s*(?:years?|yrs?|yo|y/o)(?:\s+old)?\b"
# Without "years", the number is an age only if nothing is counted: the line ends,
# or punctuation or a joining word follows. "I'm 34 minutes away" stays as typed.
BARE_AGE = _I_AM_NUMBER + r"(?=\s*(?:$|[.,;:!?)](?!\d)|(?:and|but|so|now|with|from|living|btw)\b))"
AGED_NUMBER = r"\baged\s+\d{1,3}\b"

# Presidio reads "E2" as a driver license when "explicit" is near it, because
# "explicit" contains its clue "lic". Without the ID, "forget rule E2" fails.
APP_RULE_ID = re.compile(r"[ELAP]\d{1,3}", re.IGNORECASE)


@functools.lru_cache(maxsize=1)
def _engines():
    # Imported here because loading the large spaCy model takes several seconds.
    from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, predefined_recognizers
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_anonymizer import AnonymizerEngine

    provider = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_lg"}],
    })
    analyzer = AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=["en"])
    loaded = {r.name for r in analyzer.registry.recognizers}
    for name in INDIA_RECOGNIZERS:
        if name not in loaded and hasattr(predefined_recognizers, name):
            analyzer.registry.add_recognizer(getattr(predefined_recognizers, name)())
    analyzer.registry.add_recognizer(PatternRecognizer(
        supported_entity="AGE", name="AgeStatementRecognizer", supported_language="en",
        patterns=[Pattern("age statement", AGE_STATEMENT, 0.85),
                  Pattern("bare age", BARE_AGE, 0.85),
                  Pattern("aged number", AGED_NUMBER, 0.85)]))
    return analyzer, AnonymizerEngine()


def _results(text: str) -> list:
    if not text or not text.strip():
        return []
    settings = config.load_config()["privacy"]
    analyzer, _ = _engines()
    found = analyzer.analyze(text=text, language="en", score_threshold=settings["score_threshold"])
    ignored = set(settings["ignore_entities"])
    return [r for r in found if r.entity_type not in ignored
            and not APP_RULE_ID.fullmatch(text[r.start:r.end])]


def find_pii(text: str) -> list[dict]:
    # No matched text in the result, so it is safe to log.
    return [{"type": r.entity_type, "start": r.start, "end": r.end, "score": round(r.score, 2)}
            for r in sorted(_results(text), key=lambda r: r.start)]


def redact(text: str) -> str:
    found = _results(text)
    if not found:
        return text
    _, anonymizer = _engines()
    return anonymizer.anonymize(text=text, analyzer_results=found).text


def contains_pii(text: str) -> bool:
    return bool(_results(text))
