import os
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "production"]


def _env_file() -> str:
    return ".env.test" if os.getenv("ENVIRONMENT") == "test" else ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_file(), env_file_encoding="utf-8", extra="ignore"
    )

    environment: Environment = "development"
    public_base_url: str = ""
    public_fe_app_url: str = "http://localhost:3000"
    # Comma separated list of origins allowed to send credentialed requests.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_database: str = "app"
    sql_echo: bool = False

    default_admin_email: str = "admin@mail.com"
    default_admin_password: str = "ChangeMeNow!123"
    demo_user_password: str = "Password123!"

    auth_cookie_name: str = "access_token"
    auth_refresh_cookie_name: str = "refresh_token"
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    bcrypt_cost: int = 12

    file_storage_driver: Literal["local", "cloudinary"] = "local"
    uploads_root: str = "./uploads"
    uploads_avatar_dir: str = "avatars"
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""
    cloudinary_folder: str = "avatars"

    # smtp://user:pass@host:port, smtps://... for implicit TLS, or "console".
    mail_transport: str = "console"
    mail_from: str = "Your App <no-reply@example.com>"
    mail_app_name: str = "Your App"
    mail_company_name: str = "Your Company"

    google_client_id: str = ""

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_database}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
