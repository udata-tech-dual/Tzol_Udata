from pydantic_settings import BaseSettings
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str
    ENCRYPTION_KEY: str
    ENVIRONMENT: str = "development"
    STORAGE_BASE: str = "storage/xmls"
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    ANTHROPIC_API_KEY: str = ""
    # --- FacturAPI ---
    FACTURAPI_TEST_KEY: str = Field(default="")
    FACTURAPI_LIVE_KEY: str = Field(default="")
    FACTURAPI_USER_KEY: str = Field(default="")
    FACTURAPI_MODE: str = Field(default="test")

    class Config:
        env_file = ".env"

@lru_cache()
def get_settings() -> Settings:
    return Settings()

settings = get_settings()