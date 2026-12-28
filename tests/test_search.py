"""Tests for text cleaning and both search methods.

The small hand-made corpus keeps the behaviour tests readable. The real-data tests only check
properties (result count, no test requests), not accuracy: accuracy is measured in Stage 5.
"""
import pandas as pd
import pytest

from eca.search import EmbeddingSearch, KeywordSearch, document_texts, load_change_requests
from eca.text import clean, tokenize

SMALL = pd.DataFrame({
    "cr_id": ["CR-1", "CR-2", "CR-3"],
    "title": ["Seal leaking at high temperature", "Bracket cracking under vibration", "Motor overload tripping"],
    "description": ["O-ring leaks when the fluid gets hot.", "Fatigue crack at the bend.",
                    "Thermal protection trips on hot days."],
})


@pytest.fixture(scope="session")
def model():
    from sentence_transformers import SentenceTransformer
    from eca.search import MODEL_NAME
    return SentenceTransformer(MODEL_NAME)


@pytest.fixture(scope="session")
def crs():
    return load_change_requests()


# --- Text cleaning ---

def test_clean_removes_part_numbers():
    assert clean("O-Ring 40x3 SL-004 leaking on PRT-1203") == "O-Ring 40x3 leaking on"


def test_tokenize_drops_punctuation_and_stopwords():
    assert tokenize("Hex Bolt M8x25 FS-027: loosening in operation!") == ["hex", "bolt", "m8x25", "loosening", "operation"]


def test_document_text_handles_empty_description():
    crs = pd.DataFrame({"cr_id": ["CR-1"], "title": ["Check bracket"], "description": [""]})
    assert document_texts(crs) == ["Check bracket"]


# --- Keyword search ---

def test_keyword_ranks_shared_words_first():
    assert KeywordSearch(SMALL).search("bracket crack", k=3)[0][0] == "CR-2"


def test_keyword_misses_synonyms():
    # The known weakness of keyword search: no shared word, no match.
    assert KeywordSearch(SMALL).search("seepage") == []


def test_keyword_empty_query():
    assert KeywordSearch(SMALL).search("") == []
    assert KeywordSearch(SMALL).search("the and of") == []


# --- Embedding search ---

def test_embedding_finds_synonyms(model):
    results = EmbeddingSearch(SMALL, model).search("Liquid seeps out past the sealing ring once it warms up", k=3)
    assert results[0][0] == "CR-1"


def test_embedding_scores_are_sorted(model):
    scores = [score for _, score in EmbeddingSearch(SMALL, model).search("vibration", k=3)]
    assert scores == sorted(scores, reverse=True)


def test_embedding_empty_query(model):
    assert EmbeddingSearch(SMALL, model).search("   ") == []


# --- Real data ---

def test_search_never_returns_test_requests(crs, model):
    for engine in (KeywordSearch(crs), EmbeddingSearch(crs, model)):
        results = engine.search("seal leaking when hot", k=10)
        assert len(results) == 10
        assert all(cr_id.startswith("CR-") for cr_id, _ in results)
