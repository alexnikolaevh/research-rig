from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    database_url: str = "postgresql://rig:rig@localhost:5432/research_rig"
    data_provider: Literal["mock", "schwab"] = "mock"

    schwab_app_key: str = ""
    schwab_app_secret: str = ""
    schwab_callback_url: str = "https://127.0.0.1:8182"
    schwab_token_path: str = ".secrets/schwab_token.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
