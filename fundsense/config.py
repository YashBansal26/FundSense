from functools import lru_cache
from urllib.parse import quote, urlsplit, urlunsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def with_user(url: str, user: str, password: str) -> str:
    """The same database URL with another user and password."""
    p = urlsplit(url)
    host = p.hostname or ""
    if p.port:
        host = f"{host}:{p.port}"
    return urlunsplit((p.scheme, f"{quote(user, safe='')}:{quote(password, safe='')}@{host}", p.path, p.query, p.fragment))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://fundsense:fundsense@localhost:5432/fundsense"
    readonly_database_url: str = ""
    sql_database_url: str = ""
    # used to build the two URLs above when they are not set (e.g. on Render, where only the owner URL is given)
    readonly_user: str = "fundsense_ro"
    readonly_password: str = "fundsense_ro"
    sql_user: str = "fundsense_sql"
    sql_password: str = "fundsense_sql"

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

    @model_validator(mode="after")
    def _role_urls(self):
        if not self.readonly_database_url:
            self.readonly_database_url = with_user(self.database_url, self.readonly_user, self.readonly_password)
        if not self.sql_database_url:
            self.sql_database_url = with_user(self.database_url, self.sql_user, self.sql_password)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
