from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", str(_ROOT_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ClauzaGuard ML Engine"
    app_version: str = "0.1.0"
    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = (
        "postgresql://clauzaguard:clauzaguard_dev@localhost:5432/clauzaguard"
    )
    ml_service_token: str = "clauzaguard-dev-service-token"
    cors_origins: str = "http://localhost:3000"

    # Stage 1 & 2 Ingestion / OCR settings
    preload_ocr_models: bool = False
    max_upload_bytes: int = 15 * 1024 * 1024  # 15 MB limit per spec
    ocr_min_chars_per_page: float = 50.0
    ocr_min_confidence: float = 0.55

    # Stage 4 Legal RAG settings
    embedding_model_name: str = "BAAI/bge-m3"
    embedding_max_length: int = 160

    # Stage 3 Clause Risk Classifier settings
    classifier_mode: str = "auto"  # "auto" | "checkpoint" | "fallback"
    classifier_model_dir: str = str(Path(__file__).resolve().parents[2] / "models" / "clause-classifier")
    classifier_safe_skip_threshold: float = 0.92

    # Stage 5 Grounded LLM Synthesis settings (provider-agnostic)
    llm_provider: str = "gemini"  # "gemini" | "openai" | "ollama" | "offline"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: float = 20.0
    llm_max_concurrency: int = 2

    # Business Mode (Stages B1-B6) settings — strictly additive
    policy_classifier_mode: str = "auto"  # "auto" | "checkpoint" | "fallback"
    policy_classifier_model_dir: str = str(
        Path(__file__).resolve().parents[2] / "models" / "policy-classifier"
    )
    enable_local_nli: bool = True
    nli_model_name: str = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
    nli_contradiction_threshold: float = 0.72
    contradiction_max_llm_pairs: int = 15

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def psycopg_dsn(self) -> str:
        """Strip Prisma-only query parameters like ?schema=public for psycopg."""
        if "?" not in self.database_url:
            return self.database_url
        base, query = self.database_url.split("?", 1)
        kept = [part for part in query.split("&") if not part.startswith("schema=")]
        return f"{base}?{'&'.join(kept)}" if kept else base


settings = Settings()
