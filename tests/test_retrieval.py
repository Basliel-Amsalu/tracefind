import math
import numpy as np
import pytest
from tracefind.retrieval import Document, RetrievalIndex, chunk_document, reciprocal_rank_fusion, unit_vectors


def test_chunks_have_exact_unicode_offsets_and_cover_the_source():
    text = '\n  ' + ('First 😀 sentence. A second thought.\n' * 80) + 'Last character!'
    document = Document('test', 'unicode.md', text)
    passages = chunk_document(document)
    covered = set()
    for passage in passages:
        assert passage.text == text[passage.start:passage.end]
        assert 0 < len(passage.text) <= 700
        covered.update(range(passage.start, passage.end))
    assert all(index in covered for index, char in enumerate(text) if not char.isspace())
    assert len({p.id for p in passages}) == len(passages)


def test_long_unbroken_text_terminates_and_preserves_tail():
    passages = chunk_document(Document('x', 'long.txt', 'x' * 2101))
    assert passages[-1].end == 2101
    assert len(passages) == 4
    with pytest.raises(ValueError):
        chunk_document(Document('x', 'bad', 'abc'), overlap=700)


def test_bm25_matches_an_independent_small_example(encoder):
    index = RetrievalIndex([{'title': 'a', 'text': 'apple apple'}, {'title': 'b', 'text': 'pear'}, {'title': 'c', 'text': 'apple pear'}], encoder)
    actual = index.bm25('apple')
    idf = math.log(1 + 1.5 / 2.5)
    expected_first = idf * 2 * 2.2 / (2 + 1.2 * (.25 + .75 * 2 / (5 / 3)))
    assert actual[0] == pytest.approx(expected_first)
    assert actual[1] == 0
    assert actual[0] > actual[2] > 0
    assert index.search('nonexistent_identifier_xyz', 'bm25') == []


def test_semantic_order_uses_normalized_dot_product_not_raw_magnitude():
    class Encoder:
        def encode(self, texts):
            return np.array([{'one': [100, 0], 'two': [1, 1], 'query': [1, 0]}[text] for text in texts])
    index = RetrievalIndex([{'title': 'first', 'text': 'one'}, {'title': 'second', 'text': 'two'}], Encoder())
    results = index.search('query', 'semantic')
    assert results[0]['title'] == 'first'
    assert results[0]['score'] == pytest.approx(1)
    assert results[1]['score'] == pytest.approx(1 / math.sqrt(2))


def test_rank_fusion_combines_ranks_without_double_counting_a_list():
    scores = reciprocal_rank_fusion([['a', 'b', 'b'], ['b', 'c']])
    assert scores['a'] == pytest.approx(1 / 61)
    assert scores['b'] == pytest.approx(1 / 62 + 1 / 61)
    assert scores['c'] == pytest.approx(1 / 62)


def test_zero_vectors_are_finite_and_invalid_embeddings_are_rejected():
    assert np.array_equal(unit_vectors([[0, 0]]), [[0, 0]])
    with pytest.raises(ValueError):
        unit_vectors([[float('nan'), 0]])


def test_collection_bounds_and_duplicate_titles_are_explicit(encoder):
    with pytest.raises(ValueError):
        RetrievalIndex([], encoder)
    with pytest.raises(ValueError):
        RetrievalIndex([{'title': 'x', 'text': 'x'}] * 21, encoder)
    with pytest.raises(ValueError):
        RetrievalIndex([{'title': 'x', 'text': 'x' * 120001}], encoder)
    index = RetrievalIndex([{'title': 'same', 'text': 'Same content.'}] * 2, encoder)
    assert index.documents[0].id != index.documents[1].id
