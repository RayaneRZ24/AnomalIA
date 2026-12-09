from pydantic import Field, SecretStr, field_validator
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr
    monitoring_dir: Path = Path("data/monitoring-smd")
    # Optional OpenAI-compatible endpoint for the diagnostic agent; rules are used without it.
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout: float = Field(default=30., gt=0, le=60)
    cursor_signing_key: SecretStr | None = Field(default=None, min_length=32)

    @field_validator("cursor_signing_key", mode="before")
    @classmethod
    def empty_signing_key(cls, value):
        return None if value == "" else value
