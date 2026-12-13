"""Tests for the intent classifier.

The classifier decides whether a farmer's message is an answer to the current
question or a request for help. Getting it wrong either stores a question as a
soil reading or pushes a valid answer into helper mode, so the fast paths and
the failure paths both matter.

No network: the LLM call is stubbed. These tests cover the deterministic paths
and what happens when the model answers badly, times out, or errors.
"""

import pytest

from app.services import intent_classifier as module
from app.services.intent_classifier import IntentClassifier


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


def groq_reply(word):
    return FakeResponse(200, {"choices": [{"message": {"content": word}}]})


@pytest.fixture
def classifier():
    return IntentClassifier(provider="groq", model_name="llama-3.3-70b-versatile", api_key="test-key")


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if a fast path reaches for the network."""

    def explode(*args, **kwargs):
        raise AssertionError("classifier called the LLM on a path that should be local")

    monkeypatch.setattr(module.requests, "post", explode)


# ------------------------------------------------------- local fast paths

@pytest.mark.parametrize(
    "message,parameter",
    [
        ("black", "color"),
        ("red", "color"),
        ("काली", "color"),
        ("dry", "moisture"),
        ("गीली", "moisture"),
        ("sweet", "smell"),
        ("acidic", "ph"),
        ("clay", "soil_type"),
        ("urea", "fertilizer_used"),
    ],
)
def test_valid_answers_are_classified_without_the_llm(classifier, no_network, message, parameter):
    intent, confidence = classifier.classify_intent(message, parameter, "en")
    assert intent == "answer"
    assert confidence >= 0.85


@pytest.mark.parametrize("message", ["don't know", "dont know", "not sure", "नहीं पता"])
def test_obvious_help_requests_are_classified_without_the_llm(classifier, no_network, message):
    intent, confidence = classifier.classify_intent(message, "color", "en")
    assert intent == "help_request"
    assert confidence >= 0.9


def test_a_name_is_taken_as_an_answer(classifier, no_network):
    intent, confidence = classifier.classify_intent("Ramesh", "name", "en")
    assert intent == "answer"
    assert confidence >= 0.9


def test_a_short_location_is_taken_as_an_answer(classifier, no_network):
    intent, confidence = classifier.classify_intent("Sonipat", "location", "en")
    assert intent == "answer"
    assert confidence >= 0.9


def test_location_help_request_still_reaches_helper_mode(classifier, no_network):
    intent, _ = classifier.classify_intent("नहीं पता", "location", "hi")
    assert intent == "help_request"


# ------------------------------------------------------- model paths

def test_long_answer_is_confirmed_by_the_model(classifier, monkeypatch):
    monkeypatch.setattr(module.requests, "post", lambda *a, **k: groq_reply("ANSWER"))
    intent, confidence = classifier.classify_intent(
        "the soil looked different from what the guide described, so I am unsure", "color", "en"
    )
    assert intent == "answer"
    assert confidence == pytest.approx(0.90)


def test_long_question_is_routed_to_help_by_the_model(classifier, monkeypatch):
    monkeypatch.setattr(module.requests, "post", lambda *a, **k: groq_reply("HELP"))
    intent, confidence = classifier.classify_intent(
        "I dug a pit but the water did not settle the way the guide said", "moisture", "en"
    )
    assert intent == "help_request"
    assert confidence == pytest.approx(0.90)


def test_unparseable_model_reply_falls_back_to_keywords(classifier, monkeypatch):
    monkeypatch.setattr(module.requests, "post", lambda *a, **k: groq_reply("banana"))
    intent, confidence = classifier.classify_intent("how do I check this properly", "color", "en")
    assert intent == "help_request"
    assert confidence == pytest.approx(0.70)


def test_model_error_falls_back_to_keywords(classifier, monkeypatch):
    monkeypatch.setattr(module.requests, "post", lambda *a, **k: FakeResponse(500, {}))
    intent, confidence = classifier.classify_intent("how do I check this properly", "color", "en")
    assert intent == "help_request"
    assert confidence == pytest.approx(0.70)


def test_network_exception_falls_back_to_keywords(classifier, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(module.requests, "post", boom)
    intent, confidence = classifier.classify_intent("I dug the pit and it rained after", "moisture", "en")
    assert intent == "answer"
    assert confidence == pytest.approx(0.60)


# ------------------------------------------------------- fallback rules

@pytest.mark.parametrize(
    "message,language,expected",
    [
        ("help me understand", "en", "help_request"),
        ("explain the steps", "en", "help_request"),
        ("मदद चाहिए", "hi", "help_request"),
        ("कैसे करूं", "hi", "help_request"),
        ("red soil everywhere", "en", "answer"),
    ],
)
def test_keyword_fallback(classifier, message, language, expected):
    intent, _ = classifier._fallback_classification(message, language)
    assert intent == expected
