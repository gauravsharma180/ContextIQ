"""Settings loading, in particular CORS_ORIGINS from the environment and .env files."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.main import create_app

ENV_EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


@pytest.fixture(autouse=True)
def _no_ambient_cors(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("http://localhost:5173", ["http://localhost:5173"]),
        # the value docker-compose.yml sets
        (
            "http://localhost:8080,http://localhost:5173",
            ["http://localhost:8080", "http://localhost:5173"],
        ),
        (" http://a.test , http://b.test, ", ["http://a.test", "http://b.test"]),
        ('["http://a.test", "http://b.test"]', ["http://a.test", "http://b.test"]),
        ("", []),
    ],
)
def test_cors_origins_from_environment(monkeypatch, raw, expected):
    monkeypatch.setenv("CORS_ORIGINS", raw)
    assert Settings(_env_file=None).cors_origins == expected


def test_cors_origins_from_env_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("CORS_ORIGINS=http://a.test,http://b.test\n", encoding="utf-8")
    assert Settings(_env_file=env_file).cors_origins == ["http://a.test", "http://b.test"]


def test_shipped_env_example_loads():
    assert Settings(_env_file=ENV_EXAMPLE).cors_origins == ["http://localhost:5173"]


def test_cors_origins_default():
    assert Settings(_env_file=None).cors_origins == ["http://localhost:5173"]


def test_malformed_json_cors_origins_is_a_validation_error(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", '["http://a.test"')
    with pytest.raises(ValidationError, match="cors_origins"):
        Settings(_env_file=None)


def test_every_configured_origin_passes_cors_preflight(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:8080,http://localhost:5173")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())  # no `with`: preflight needs no startup or database
        for origin, allowed in [
            ("http://localhost:8080", True),
            ("http://localhost:5173", True),
            ("http://evil.test", False),
        ]:
            r = client.options(
                "/api/v1/health",
                headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
            )
            assert r.headers.get("access-control-allow-origin") == (origin if allowed else None)
    finally:
        get_settings.cache_clear()
