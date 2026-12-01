"""Process-wide singletons (embedding model, LLM client). Loaded once, reused
across requests. Tests swap them via FastAPI dependency_overrides."""
from functools import lru_cache

from app.core.config import get_settings
from app.services.embedding_service import Embedder, build_embedder
from app.services.llm_service import LLMProvider, build_llm


@lru_cache
def get_embedder() -> Embedder:
    return build_embedder(get_settings())


@lru_cache
def get_llm() -> LLMProvider:
    return build_llm(get_settings())
