"""Tests for retrieval.

Two things are covered: the behaviour retrieve() promises (k chunks, the asked
parameter only, the requested language first) and the labelled retrieval eval in
eval/questions.jsonl, so the hit rate cannot quietly regress.
"""

import json
import os
import sys

import pytest

from app.services.rag_engine import RAGEngine

EVAL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "eval")
QUESTIONS_PATH = os.path.join(EVAL_DIR, "questions.jsonl")


@pytest.fixture(scope="module")
def engine():
    rag = RAGEngine()
    if not rag.is_ready():
        pytest.skip("FAISS index not present; run the preprocessing script first")
    return rag


def test_retrieve_returns_k_chunks(engine):
    chunks = engine.retrieve("how do I check soil colour", "color", "en", k=3)
    assert len(chunks) == 3
    assert all(isinstance(chunk, str) and chunk for chunk in chunks)


def test_retrieve_with_sources_matches_retrieve(engine):
    query = "how do I check soil colour"
    plain = engine.retrieve(query, "color", "en", k=4)
    sourced = engine.retrieve_with_sources(query, "color", "en", k=4)
    assert [chunk["text"] for chunk in sourced] == plain


def test_retrieval_stays_on_the_requested_parameter(engine):
    """A colour question must not come back with moisture or fertiliser chunks."""
    for parameter in ("color", "moisture", "smell", "ph"):
        results = engine.retrieve_with_sources(f"how do I check the {parameter}", parameter, "en", k=4)
        assert results, f"no chunks for {parameter}"
        for result in results:
            assert result["parameter"] in (None, parameter), (
                f"{parameter} query returned a {result['parameter']} chunk"
            )


def test_requested_language_comes_first(engine):
    results = engine.retrieve_with_sources("मिट्टी की नमी कैसे जांचें", "moisture", "hi", k=3)
    assert results[0]["language"] == "hi"


def test_empty_index_returns_nothing(engine):
    empty = RAGEngine.__new__(RAGEngine)
    empty.index = None
    empty.metadata = {}
    assert empty.retrieve("anything", "color", "en") == []
    assert empty.retrieve_with_sources("anything", "color", "en") == []


def _load_questions():
    with open(QUESTIONS_PATH, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


@pytest.mark.parametrize("k,minimum_hit_rate", [(3, 0.90), (1, 0.75)])
def test_labelled_retrieval_eval_holds(engine, k, minimum_hit_rate):
    """The labelled set in eval/questions.jsonl must keep its hit rate.

    The scoring was tuned on this set, so these floors are regression guards,
    not an unbiased estimate of quality.
    """
    questions = _load_questions()
    hits = 0
    for question in questions:
        results = engine.retrieve_with_sources(
            question["question"], question["parameter"], question["language"], k=k
        )
        modules = [result.get("module_name") for result in results]
        if any(module in set(question["expected_modules"]) for module in modules):
            hits += 1

    hit_rate = hits / len(questions)
    assert hit_rate >= minimum_hit_rate, f"hit@{k} dropped to {hit_rate:.1%} over {len(questions)} questions"
