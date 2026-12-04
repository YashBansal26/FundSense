from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://fundsense:fundsense@localhost:5432/fundsense"
    readonly_database_url: str = "postgresql://fundsense_ro:fundsense_ro@localhost:5432/fundsense"
    sql_database_url: str = "postgresql://fundsense_sql:fundsense_sql@localhost:5432/fundsense"

    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384

    risk_free_rate: float = 0.065
    risk_free_rate_source: str = "RBI 91-day T-bill yield (set manually)"

    api_url: str = "http://localhost:8000"

    # observability (optional)
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    llm_prices: str = ""
    sql_row_limit: int = 200


@lru_cache
def get_settings() -> Settings:
    return Settings()
