from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration driven by environment variables."""

    app_name: str = "CompliLens API"
    database_url: str = "sqlite:///./complilens.db"
    jwt_secret: str = "complilens-dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    upload_dir: Path = Path("uploads")
    ocr_cache_dir: Path = Path("ocr_cache")
    storage_backend: str = "local"  # local | supabase
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "complilens-media"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
