import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import Field
from sqlalchemy.engine import URL
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND = Path(__file__).resolve().parents[2]


def postgres_url(*, test: bool = False) -> str:
    """Use the same credentials on the host and in Compose without duplicating URLs."""
    local = dotenv_values(BACKEND.parent / ".env")
    prefix = "TEST_POSTGRES_" if test else "POSTGRES_"

    def read(name: str, default: str = "") -> str:
        key = prefix + name
        value = os.environ.get(key, local.get(key, default))
        if not value:
            raise ValueError(f"Set {key} in the repository .env")
        return value

    return URL.create(
        "postgresql+asyncpg", username=read("USER"), password=read("PASSWORD"),
        host=read("HOST", "localhost"), port=int(read("PORT", "5433" if test else "5432")),
        database=read("DB"),
    ).render_as_string(hide_password=False)


class Settings(BaseSettings):
    PROJECT_NAME: str = "Triage Engine API"
    SECRET_KEY: str = Field(min_length=32, repr=False)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    DATABASE_URL: str = Field(default_factory=postgres_url, repr=False)
    # Comma-separated list of browser origins allowed by CORS
    CORS_ORIGINS: str = Field(
        default_factory=lambda: f"http://localhost:{os.environ.get('DASHBOARD_PORT') or 5173}")
    INGEST_ORIGINS: str = "http://localhost:3000"
    # Static analyzer (Node). ANALYZER_DIR defaults to backend/analyzer
    ANALYZER_DIR: str | None = None
    NODE_BIN: str = "node"
    AI_ENCRYPTION_KEY: str | None = Field(default=None, repr=False)
    OPENAI_API_KEY: str | None = Field(default=None, repr=False)
    GEMINI_API_KEY: str | None = Field(default=None, repr=False)

    model_config = SettingsConfigDict(env_file=BACKEND / ".env", hide_input_in_errors=True)

settings = Settings()
