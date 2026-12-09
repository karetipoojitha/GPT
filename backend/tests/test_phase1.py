"""Phase 1 tests: API boots, health endpoint works, secrets stay hidden."""
import logging

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging_config import RedactSecretsFilter
from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "MoodGPT"
    assert "azure_openai_configured" in body
    assert body["llm_provider"] in {"azure", "openai_compatible"}
    assert isinstance(body["llm_configured"], bool)
    assert body["emotion_model"]


def test_root_returns_welcome():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["health"] == "/api/health"


def test_health_never_exposes_api_key():
    body = client.get("/api/health").text.lower()
    assert "api_key" not in body
    assert "secret" not in body


def test_secretstr_masks_key():
    settings = Settings(azure_openai_api_key="super-secret-value-123")
    assert "super-secret-value-123" not in repr(settings)
    assert settings.azure_openai_api_key.get_secret_value() == "super-secret-value-123"


def test_placeholder_values_are_not_treated_as_configured():
    settings = Settings(
        azure_openai_api_key="your-azure-openai-key-here",
        azure_openai_endpoint="https://your-resource-name.openai.azure.com/",
        azure_openai_deployment="your-chat-deployment-name",
    )
    assert settings.azure_openai_configured is False


def test_log_filter_redacts_secrets():
    f = RedactSecretsFilter(extra_secrets=["abc123xyz789"])
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1,
        "api_key=abc123xyz789 Authorization: Bearer tok.en-value", None, None,
    )
    f.filter(record)
    assert "abc123xyz789" not in record.msg
    assert "tok.en-value" not in record.msg
    assert "***REDACTED***" in record.msg


def test_health_reports_database_problems():
    """If the database can't be queried, health says "degraded" instead of crashing."""
    from app.db.database import get_db

    class BrokenSession:
        def execute(self, *_):
            raise RuntimeError("disk I/O error")

    app.dependency_overrides[get_db] = lambda: BrokenSession()
    try:
        body = client.get("/api/health").json()
    finally:
        app.dependency_overrides.clear()
    assert body["status"] == "degraded"
    assert body["database_ok"] is False
