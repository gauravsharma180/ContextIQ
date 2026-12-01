"""Application settings, loaded from environment variables / .env."""
import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ContextIQ"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # --- Storage -----------------------------------------------------------
    database_url: str = "postgresql+psycopg://contextiq:contextiq@localhost:5432/contextiq"
    upload_dir: Path = Path("data/uploads")
    max_file_mb: int = 10
    max_pages: int = 300

    # --- Embeddings --------------------------------------------------------
    # "sentence-transformers" = real local semantic model (default).
    # "hash" = deterministic lexical hashing embedder; offline, for tests/dev only.
    embedding_provider: Literal["sentence-transformers", "hash"] = "sentence-transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    embedding_batch_size: int = 32

    # --- Chunking ----------------------------------------------------------
    # all-MiniLM-L6-v2 truncates input at 256 word pieces, so chunks are sized
    # in words to stay under that limit (~180 words ~= 230-250 word pieces).
    chunk_size_words: int = 180
    chunk_overlap_words: int = 30
    chunker_version: str = "v1"

    # --- Retrieval ---------------------------------------------------------
    default_top_k: int = 4
    max_top_k: int = 12
    # Cosine distance (0 = identical, 2 = opposite). Chunks above this are
    # treated as non-evidence. Tune it on your own labelled questions.
    max_distance: float = 0.75

    # --- LLM ---------------------------------------------------------------
    # "gemini" = Google Gemini through a LangChain chain (langchain-google-genai).
    # "extractive" = no LLM; answer is built from the retrieved passages (offline dev mode).
    llm_provider: Literal["gemini", "extractive"] = "gemini"
    gemini_api_key: str = ""
    # "gemini-flash-latest" tracks Google's newest Flash release. Pin a specific
    # stable model (e.g. "gemini-3.6-flash") for reproducible behaviour.
    gemini_model: str = "gemini-flash-latest"
    llm_timeout_seconds: int = 30
    llm_temperature: float = 0.2
    history_turns: int = 3

    # --- HTTP --------------------------------------------------------------
    # Comma-separated or a JSON list. NoDecode stops pydantic-settings from
    # JSON-parsing the raw string before the validator below sees it.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if not isinstance(value, str):
            return value
        if value.strip().startswith("["):
            return json.loads(value)
        return [v.strip() for v in value.split(",") if v.strip()]

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
