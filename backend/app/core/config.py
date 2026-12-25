from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV), str(_BACKEND_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "OpsPilot AI Operations & Incident Intelligence"
    APP_VERSION: str = "1.1.0"
    ENVIRONMENT: str = "development"

    # Database: PostgreSQL in production/Docker, SQLite fallback for zero-setup local dev
    DATABASE_URL: str = "sqlite:///./opspilot.db"

    # Security / JWT
    JWT_SECRET_KEY: str = "opspilot-dev-secret-change-in-production-9f8e7d6c5b4a"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Optional external telemetry backends
    PROMETHEUS_URL: str = "http://prometheus:9090"
    LOKI_URL: str = "http://loki:3100"
    OTEL_SERVICE_NAME: str = "opspilot-backend"

    # Google Gemini API configuration (falls back to offline deterministic RAG when unset)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"

    # Webhook / Alerting
    ALERT_WEBHOOK_URL: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
