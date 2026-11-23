from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://task_tracker:change_me@localhost:5432/task_tracker"
    migration_database_url: str | None = None

    # Без значения по умолчанию: секрет задаётся только окружением/.env (п. ТЗ
    # "Требования к безопасности"), сервер без него не запустится.
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    cookie_name: str = "access_token"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    admin_email: str = "admin@example.com"
    admin_login: str = "admin"
    admin_password: str = "change_me"

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
