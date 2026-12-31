from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PromptLab AI"
    app_version: str = "1.1.0"
    app_env: str = "development"
    debug: bool = False
    public_demo_mode: bool = False
    secret_key: str = "dev-insecure-change-in-production"
    cors_origins: str = (
        "https://vinaykumar2320.github.io,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8000,http://127.0.0.1:8000"
    )

    database_url: str = "sqlite:///./promptlab.db"
    redis_url: str = ""
    static_dir: str = ""

    default_execution_mode: str = "instant_demo"
    allow_local_ollama: bool = True
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_keep_alive: str = "5m"
    ollama_max_concurrency: int = 2

    log_content: bool = False
    enable_semantic_cache_default: bool = False
    ssrf_block_private_ips: bool = True
    max_request_size_mb: int = 5
    max_upload_size_mb: int = 5
    rate_limit_requests_per_minute: int = 120
    session_ttl_hours: int = 24

    default_max_concurrency: int = 4
    default_request_timeout_seconds: float = 60.0
    default_max_tokens: int = 2048
    default_session_budget_usd: float = 5.0

    # Optional server-side keys (for private self-hosted instances only)
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    xai_api_key: str = ""
    openrouter_api_key: str = ""
    mistral_api_key: str = ""
    huggingface_api_key: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def project_root(self) -> Path:
        return Path(__file__).resolve().parents[3]


@lru_cache
def get_settings() -> Settings:
    return Settings()
