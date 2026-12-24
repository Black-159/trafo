import secrets
from functools import lru_cache
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Required values have no default: a missing secret stops the app at startup."""

    # hide_input_in_errors keeps the secrets out of the log when a value is refused.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: str
    api_key: str = Field(min_length=12)
    field_access_code: str = Field(min_length=4)
    # Signs the sign-in cookies. If it is not set, people sign in again after every restart.
    session_secret: str = Field(default_factory=lambda: secrets.token_hex(32), min_length=32)
    base_url: str = "http://localhost:8000"

    @model_validator(mode="after")
    def refuse_example_secrets_in_public(self) -> Self:
        is_public = self.base_url.startswith("https://")
        if is_public and any("change-me" in s for s in (self.api_key, self.field_access_code)):
            raise ValueError("replace the change-me secrets before serving over https")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
