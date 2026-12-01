import hashlib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from tracefind.app import create_app
from tracefind.retrieval import tokenize


class FakeEncoder:
    """Deterministic test vectors, never presented as real semantic inference."""
    def encode(self, texts):
        vectors = np.zeros((len(texts), 32), dtype=np.float32)
        for row, text in enumerate(texts):
            for term in tokenize(text):
                index = int(hashlib.sha256(term.encode()).hexdigest()[:8], 16) % 32
                vectors[row, index] += 1
        return vectors


@pytest.fixture
def encoder():
    return FakeEncoder()


@pytest.fixture
def client(encoder):
    with TestClient(create_app(encoder=encoder), base_url='https://tracefind.test') as instance:
        yield instance
