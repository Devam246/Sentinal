from typing import Literal

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SENTINEL_", hide_input_in_errors=True)

    db_host: Literal["db", "localhost", "127.0.0.1"] = "db"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_password: SecretStr = Field(min_length=32, max_length=128)
    jwt_key: SecretStr
    limiter_key: SecretStr
    db_timeout_seconds: int = Field(default=3, ge=2, le=10)
    pool_size: int = Field(default=5, ge=1, le=10)
    log_level: Literal["INFO", "WARNING", "ERROR"] = "INFO"


def load_settings() -> Settings:
    try:
        settings = Settings()
    except ValidationError:
        raise RuntimeError("Invalid Sentinel environment configuration") from None
    if not settings.db_password.get_secret_value().isalnum():
        raise RuntimeError("Expected an alphanumeric generated database password")
    keys = [settings.jwt_key.get_secret_value(), settings.limiter_key.get_secret_value()]
    if (
        any(len(k) != 64 or any(c not in "0123456789abcdef" for c in k) for k in keys)
        or len(set([*keys, settings.db_password.get_secret_value()])) != 3
    ):
        raise RuntimeError("Expected independent generated authentication keys")
    return settings
