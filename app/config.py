from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/loandb"
    redis_url: str = "redis://localhost:6379"
    api_key: str = "dev-api-key-change-in-prod"
    app_name: str = "Loan Eligibility Service"
    debug: bool = False
    redis_ttl: int = 300


settings = Settings()
