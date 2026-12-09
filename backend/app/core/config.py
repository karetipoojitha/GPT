"""Centralised application settings.

All configuration (including secrets) is read from environment variables or a
local `.env` file. Nothing sensitive is ever hard-coded in source.
"""
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Lets `LLM_TEMPERATURE=null` in .env mean "don't send temperature".
        env_parse_none_str="null",
    )

    # ---------- App ----------
    app_name: str = "MoodGPT"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # ---------- Which LLM service to use ----------
    # "azure"             -> Azure OpenAI (the project's target platform)
    # "openai_compatible" -> any OpenAI-compatible API: Groq (default below),
    #                        OpenAI, ... Switch by editing .env only.
    llm_provider: Literal["azure", "openai_compatible"] = "azure"

    # ---------- Azure OpenAI ----------
    # SecretStr hides the value in repr()/logs: it prints as '**********'.
    azure_openai_api_key: SecretStr | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_api_version: str = "2024-10-21"
    azure_openai_deployment: str | None = None

    # ---------- OpenAI-compatible API (defaults: Groq) ----------
    openai_compatible_base_url: str = "https://api.groq.com/openai/v1"
    openai_compatible_api_key: SecretStr | None = None
    openai_compatible_model: str = "openai/gpt-oss-120b"

    # ---------- LLM generation ----------
    # Reasoning models (gpt-5, o-series) only accept the default temperature:
    # set LLM_TEMPERATURE=null for those deployments.
    llm_temperature: float | None = Field(default=0.7, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=2000, ge=1, le=16000)
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)

    # ---------- Sentiment & emotion (Hugging Face models, run with ONNX Runtime) ----------
    # Sentiment: negative / neutral / positive
    # (ONNX export of cardiffnlp/twitter-roberta-base-sentiment-latest)
    sentiment_model: str = "Xenova/twitter-roberta-base-sentiment-latest"
    sentiment_onnx_file: str = "onnx/model_quantized.onnx"
    # Emotion: GoEmotions, 28 fine-grained labels, grouped into
    # Happy / Sad / Angry / Frustrated / Confused / Neutral by the service layer.
    emotion_model: str = "SamLowe/roberta-base-go_emotions-onnx"
    emotion_onnx_file: str = "onnx/model_quantized.onnx"
    # Load models when the server starts (set false to speed up tests).
    load_models_on_startup: bool = True

    # ---------- Input validation ----------
    max_message_length: int = Field(default=4000, ge=1, le=20000)

    # ---------- Database ----------
    database_url: str = "sqlite:///./data/moodgpt.db"

    # ---------- Memory ----------
    memory_window: int = Field(default=10, ge=1, le=100)

    # ---------- Monitoring & evaluation (Phase 7) ----------
    # How many replies one click of "Run AI evaluation" scores. Each one is an
    # extra LLM call, so keep this small on free plans with rate limits.
    evaluation_batch_size: int = Field(default=5, ge=1, le=20)

    # ---------- Mood check-ins ----------
    # After this many sad / angry / frustrated messages in a row, the reply gently checks in...
    check_in_streak: int = Field(default=3, ge=2, le=20)
    # ...but at most once per this many replies, so it never nags.
    check_in_cooldown: int = Field(default=6, ge=1, le=50)

    # ---------- Reading links (web pages, PDFs, YouTube) ----------
    link_reader_enabled: bool = True
    # Characters of linked content sent to the AI (shared between the links in one
    # message). ~4 characters = 1 token; the free Groq plan allows 8,000 tokens per
    # minute, and each reply reserves LLM_MAX_TOKENS of that.
    link_max_chars: int = Field(default=12_000, ge=1_000, le=200_000)
    link_max_per_message: int = Field(default=2, ge=1, le=5)
    link_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    link_max_bytes: int = Field(default=5_000_000, ge=100_000, le=50_000_000)
    # ---------- Reading pictures (images, PDFs without text) ----------
    # A model that can see images, on the same provider and key as the chat model
    # (on Azure: the deployment name). Empty = pictures aren't read.
    vision_model: str | None = "qwen/qwen3.8-27b"
    vision_max_pages: int = Field(default=3, ge=1, le=20)    # pages of a PDF read as pictures
    vision_max_tokens: int = Field(default=2000, ge=100, le=16000)

    # ---------- Voice messages ----------
    # Speech-to-text model, same provider and key as the chat model (Azure: deployment name).
    # Empty = the microphone button is turned off.
    transcribe_model: str | None = "whisper-large-v3-turbo"
    transcribe_language: str | None = None    # e.g. "en"; empty = detect the language
    voice_max_bytes: int = Field(default=10_000_000, ge=10_000)   # about 10 minutes of browser audio

    # Biggest file that can be attached to a message (PDF, Word, text, CSV, images).
    file_max_bytes: int = Field(default=10_000_000, ge=100_000, le=100_000_000)
    # With linked content in the prompt, only this many earlier messages are sent as memory.
    link_memory_window: int = Field(default=4, ge=0, le=100)

    # ---------- Login ----------
    # How long you stay logged in on a browser.
    session_days: int = Field(default=7, ge=1, le=365)
    # Send the login cookie only over HTTPS. Keep false for http://localhost; set true
    # when the app is served over HTTPS.
    cookie_secure: bool = False

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def azure_openai_configured(self) -> bool:
        """True only when every Azure value is filled in with a non-placeholder."""
        return _all_real(
            _secret(self.azure_openai_api_key),
            self.azure_openai_endpoint,
            self.azure_openai_deployment,
        )

    @property
    def openai_compatible_configured(self) -> bool:
        return _all_real(
            _secret(self.openai_compatible_api_key),
            self.openai_compatible_base_url,
            self.openai_compatible_model,
        )

    @property
    def llm_configured(self) -> bool:
        """Is the currently selected LLM provider ready to use?"""
        if self.llm_provider == "azure":
            return self.azure_openai_configured
        return self.openai_compatible_configured

    @property
    def secret_values(self) -> list[str]:
        """Raw secret values, used only to mask them in logs."""
        return [s for s in (_secret(self.azure_openai_api_key), _secret(self.openai_compatible_api_key)) if s]


def _secret(value: SecretStr | None) -> str:
    return value.get_secret_value() if value else ""


def _all_real(*values: str | None) -> bool:
    """All values present and none is a `your-...` placeholder from .env.example."""
    return all(v and "your-" not in v for v in values)


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (read once per process)."""
    return Settings()
