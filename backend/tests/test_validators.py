"""Tests for the answer validators.

These cover the claim that a farmer's answer is validated before it reaches the
report: the eight parameter validators, the English and Hindi vocabulary, the
pH number parser, and the help-request detection that sends someone to helper
mode instead of storing a bad answer.
"""

import pytest

from app.services import validators


# ---------------------------------------------------------------- colour

@pytest.mark.parametrize(
    "answer,language,expected",
    [
        ("black", "en", "black"),
        ("Kali", "en", "black"),
        ("dark", "en", "black"),
        ("red", "en", "red"),
        ("lal", "en", "red"),
        ("brown", "en", "brown"),
        ("yellow", "en", "yellow"),
        ("grey", "en", "grey"),
        ("gray", "en", "grey"),
        ("काली", "hi", "black"),
        ("लाल", "hi", "red"),
        ("भूरी", "hi", "brown"),
        ("पीला", "hi", "yellow"),
        ("सुराही", "hi", "grey"),
    ],
)
def test_color_accepts_both_languages(answer, language, expected):
    result = validators.validate_color(answer, language)
    assert result.is_confident is True
    assert result.value == expected


def test_color_matches_inside_a_sentence():
    result = validators.validate_color("I think the soil is dark brown", "en")
    assert result.is_confident is True
    assert result.value in {"black", "brown"}


def test_color_rejects_nonsense():
    result = validators.validate_color("banana", "en")
    assert result.is_confident is False
    assert result.value is None


# ---------------------------------------------------------------- moisture

@pytest.mark.parametrize(
    "answer,language,expected",
    [
        ("dry", "en", "dry"),
        ("wet", "en", "wet"),
        ("moist", "en", "moist"),
        ("sukhi", "en", "dry"),
        ("geeli", "en", "wet"),
        ("बहुत सूखी", "hi", "very_dry"),
        ("गीली", "hi", "wet"),
        ("नम", "hi", "moist"),
    ],
)
def test_moisture_accepts_both_languages(answer, language, expected):
    result = validators.validate_moisture(answer, language)
    assert result.is_confident is True
    assert result.value == expected


# ---------------------------------------------------------------- smell

@pytest.mark.parametrize(
    "answer,language,expected",
    [
        ("sweet", "en", "sweet"),
        ("earthy", "en", "earthy"),
        ("sour", "en", "sour"),
        ("rotten", "en", "rotten"),
        ("mitti", "en", "earthy"),
        ("मीठी", "hi", "sweet"),
        ("खट्टी", "hi", "sour"),
        ("सड़ी", "hi", "rotten"),
    ],
)
def test_smell_accepts_both_languages(answer, language, expected):
    result = validators.validate_smell(answer, language)
    assert result.is_confident is True
    assert result.value == expected


# ---------------------------------------------------------------- pH

@pytest.mark.parametrize(
    "answer,expected_value,expected_category",
    [
        ("4.0", 4.0, "very_acidic"),
        ("5.0", 5.0, "very_acidic"),
        ("6.0", 6.0, "acidic"),
        ("6.5", 6.5, "neutral"),
        ("7", 7.0, "neutral"),
        ("7.5", 7.5, "neutral"),
        ("8.0", 8.0, "alkaline"),
        ("9.0", 9.0, "very_alkaline"),
        ("around 6.2", 6.2, "acidic"),
    ],
)
def test_ph_parses_numbers_into_categories(answer, expected_value, expected_category):
    result = validators.validate_ph(answer, "en")
    assert result.is_confident is True
    assert result.ph_value == pytest.approx(expected_value)
    assert result.value == expected_category


def test_ph_rejects_a_number_outside_the_scale():
    result = validators.validate_ph("20", "en")
    assert result.is_confident is False
    assert result.value is None


@pytest.mark.parametrize(
    "answer,language,expected",
    [
        ("acidic", "en", "acidic"),
        ("neutral", "en", "neutral"),
        ("alkaline", "en", "alkaline"),
        ("basic", "en", "alkaline"),
        ("अम्लीय", "hi", "acidic"),
        ("तटस्थ", "hi", "neutral"),
        ("क्षारीय", "hi", "alkaline"),
    ],
)
def test_ph_accepts_category_words(answer, language, expected):
    result = validators.validate_ph(answer, language)
    assert result.is_confident is True
    assert result.value == expected


# ---------------------------------------------------------------- soil type

@pytest.mark.parametrize(
    "answer,language",
    [
        ("clay", "en"),
        ("sandy", "en"),
        ("loamy", "en"),
        ("चिकनी", "hi"),
        ("रेतीली", "hi"),
    ],
)
def test_soil_type_accepts_both_languages(answer, language):
    result = validators.validate_soil_type(answer, language)
    assert result.is_confident is True
    assert result.value


# ---------------------------------------------------------------- earthworms

@pytest.mark.parametrize("answer", ["yes", "no", "many", "few"])
def test_earthworms_accepts_yes_no(answer):
    result = validators.validate_earthworms(answer, "en")
    assert result.is_confident is True
    assert result.value


# ---------------------------------------------------------------- location

@pytest.mark.parametrize("answer", ["Sonipat", "Delhi", "my village is Balgad", "सोनीपत"])
def test_location_accepts_any_place_name(answer):
    result = validators.validate_location(answer, "en")
    assert result.is_confident is True
    assert result.value


def test_location_rejects_a_two_letter_answer():
    result = validators.validate_location("ok", "en")
    assert result.is_confident is False


# ---------------------------------------------------------------- fertiliser

@pytest.mark.parametrize("answer", ["yes", "no", "urea", "dap"])
def test_fertilizer_accepts_yes_no_and_names(answer):
    result = validators.validate_fertilizer_used(answer, "en")
    assert result.is_confident is True
    assert result.value


# ---------------------------------------------------------------- help mode

@pytest.mark.parametrize(
    "answer,language",
    [
        ("help", "en"),
        ("I don't know", "en"),
        ("not sure", "en"),
        ("no idea", "en"),
        ("मदद", "hi"),
        ("नहीं पता", "hi"),
        ("पता नहीं", "hi"),
    ],
)
def test_help_requests_are_not_stored_as_answers(answer, language):
    """Every validator has to fall through to helper mode instead of guessing."""
    for validator in (
        validators.validate_color,
        validators.validate_moisture,
        validators.validate_smell,
        validators.validate_ph,
        validators.validate_soil_type,
        validators.validate_earthworms,
        validators.validate_fertilizer_used,
    ):
        result = validator(answer, language)
        assert result.is_confident is False, f"{validator.__name__} stored a help request"
        assert result.value is None


def test_help_request_wins_over_a_valid_word_in_the_same_sentence():
    result = validators.validate_color("help, I don't know the colour", "en")
    assert result.is_confident is False
