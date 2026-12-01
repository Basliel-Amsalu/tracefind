from collections import Counter
from dataclasses import dataclass
import hashlib
import math
import re
import numpy as np


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    text: str


@dataclass(frozen=True)
class Passage:
    id: str
    document_id: str
    title: str
    text: str
    start: int
    end: int


def tokenize(text):
    return re.findall(r"\w+", text.casefold(), flags=re.UNICODE)


def chunk_document(document, size=700, overlap=100):
    if size < 100 or not 0 <= overlap < size:
        raise ValueError('Invalid chunk boundaries.')
    chunks, start, text = [], 0, document.text
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind('\n', start + size // 2, end), text.rfind(' ', start + size // 2, end))
            if boundary > start:
                end = boundary
        section = text[start:end]
        left = start + len(section) - len(section.lstrip())
        right = end - (len(section) - len(section.rstrip()))
        if left < right:
            chunks.append(Passage(f'{document.id}:{left}:{right}', document.id, document.title, text[left:right], left, right))
        if end == len(text):
            break
        next_start = max(start + 1, end - overlap)
        while 0 < next_start < end and not text[next_start - 1].isspace():
            next_start += 1
        start = next_start
    return chunks


def unit_vectors(values):
    matrix = np.asarray(values, dtype=np.float32)
    if matrix.ndim != 2 or not np.all(np.isfinite(matrix)):
        raise ValueError('Invalid embedding matrix.')
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(norms, 1e-12)


def reciprocal_rank_fusion(rankings, k=60):
    scores = Counter()
    for ranking in rankings:
        for rank, identifier in enumerate(dict.fromkeys(ranking), start=1):
            scores[identifier] += 1 / (k + rank)
    return dict(scores)


class RetrievalIndex:
    def __init__(self, inputs, encoder):
        if not 1 <= len(inputs) <= 20 or sum(len(d['text']) for d in inputs) > 120000:
            raise ValueError('Use 1–20 documents and up to 120,000 total characters.')
        self.documents = tuple(Document(hashlib.sha256(f"{i}\0{d['title']}\0{d['text']}".encode()).hexdigest()[:16], d['title'], d['text']) for i, d in enumerate(inputs))
        self.passages = tuple(p for document in self.documents for p in chunk_document(document))
        if not self.passages or len(self.passages) > 400:
            raise ValueError('The collection needs 1–400 nonempty passages.')
        self.encoder = encoder
        self.vectors = unit_vectors(encoder.encode([p.text for p in self.passages]))
        if len(self.vectors) != len(self.passages):
            raise ValueError('Embedding count differs from passage count.')
        self.tokens = tuple(Counter(tokenize(p.text)) for p in self.passages)
        self.lengths = tuple(sum(row.values()) for row in self.tokens)
        self.average_length = sum(self.lengths) / len(self.lengths) or 1
        self.document_frequency = Counter(token for row in self.tokens for token in row)

    def bm25(self, query):
        terms, count = set(tokenize(query)), len(self.passages)
        scores = []
        for frequencies, length in zip(self.tokens, self.lengths):
            score = 0.0
            for term in terms:
                frequency = frequencies.get(term, 0)
                if not frequency:
                    continue
                df = self.document_frequency[term]
                idf = math.log(1 + (count - df + .5) / (df + .5))
                score += idf * frequency * 2.2 / (frequency + 1.2 * (.25 + .75 * length / self.average_length))
            scores.append(score)
        return scores

    def search(self, query, method='hybrid', limit=5):
        lexical = self.bm25(query)
        vector = unit_vectors(self.encoder.encode([query]))[0]
        semantic = self.vectors @ vector
        def ranking(scores):
            return sorted((i for i, value in enumerate(scores) if value > 0), key=lambda i: (-float(scores[i]), self.passages[i].id))
        lexical_order, semantic_order = ranking(lexical), ranking(semantic)
        lexical_ranks = {i: r for r, i in enumerate(lexical_order, 1)}
        semantic_ranks = {i: r for r, i in enumerate(semantic_order, 1)}
        if method == 'bm25':
            ordered, scores = lexical_order, lexical
        elif method == 'semantic':
            ordered, scores = semantic_order, semantic
        elif method == 'hybrid':
            scores = reciprocal_rank_fusion([lexical_order[:50], semantic_order[:50]])
            ordered = sorted(scores, key=lambda i: (-scores[i], self.passages[i].id))
        else:
            raise ValueError('Unknown retrieval method.')
        results = []
        for i in ordered[:limit]:
            p = self.passages[i]
            results.append({'id': p.id, 'documentId': p.document_id, 'title': p.title, 'text': p.text,
                            'start': p.start, 'end': p.end, 'score': float(scores[i]),
                            'bm25Score': float(lexical[i]), 'cosine': float(semantic[i]),
                            'bm25Rank': lexical_ranks.get(i), 'semanticRank': semantic_ranks.get(i)})
        return results
