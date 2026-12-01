"""Embedding configuration: MiniLM is the default model and chunking is sized
to its input window. (Loading the real model is exercised by the Docker image,
which downloads it at build time; the suite itself stays offline.)"""
from app.core.config import Settings
from app.services.embedding_service import (
    SentenceTransformerEmbedder,
    build_embedder,
)

MINILM = "sentence-transformers/all-MiniLM-L6-v2"


def test_minilm_is_the_default_embedder():
    settings = Settings(embedding_provider="sentence-transformers")
    embedder = build_embedder(settings)
    assert isinstance(embedder, SentenceTransformerEmbedder)
    assert embedder.model_name == MINILM
    assert embedder.dim == 384


def test_empty_document_list_does_not_load_model():
    embedder = SentenceTransformerEmbedder(MINILM, 384)
    assert embedder.embed_documents([]) == []
    assert embedder._model is None


def test_default_chunk_size_fits_minilm_input_window():
    s = Settings()
    # MiniLM truncates at 256 word pieces; English averages ~1.3 pieces per word.
    assert s.chunk_size_words * 1.3 < 256
    assert 0 < s.chunk_overlap_words < s.chunk_size_words


