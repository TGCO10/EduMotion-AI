"""
Application configuration loaded from environment variables / .env file.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv(BASE_DIR / ".env")


class Settings:
    PROJECT_NAME: str = "EduMotion AI"
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

    # Database (async via asyncpg)
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "edumotion")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "edumotion_pass")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "edumotion")
    POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "db")
    POSTGRES_PORT: str = os.getenv("POSTGRES_PORT", "5432")

    @property
    def DATABASE_URL(self) -> str:
        override = os.getenv("DATABASE_URL")
        if override:
            return override
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    # JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "CHANGE_ME_IN_PRODUCTION")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

    # Redis / Celery
    REDIS_HOST: str = os.getenv("REDIS_HOST", "redis")
    REDIS_PORT: str = os.getenv("REDIS_PORT", "6379")

    @property
    def CELERY_BROKER_URL(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/0"

    @property
    def CELERY_RESULT_BACKEND(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/1"

    # CORS — comma-separated list or "*"
    CORS_ORIGINS: list = [
        origin.strip() for origin in os.getenv("CORS_ORIGINS", "*").split(",") if origin.strip()
    ]

    # Storage
    STORAGE_DIR: str = os.getenv("STORAGE_DIR", "storage")

    # ── LTX-Video (self-hosted Colab worker) ─────────────────────────────────
    # Public tunnel URL for colab_worker/ltx_server.py, e.g.
    # https://xxxx-xx-xx-xx-xx.ngrok-free.app
    LTX_VIDEO_API_URL: str = os.getenv("LTX_VIDEO_API_URL", "").strip().rstrip("/")
    # Optional shared secret sent as X-API-Key and checked by the worker.
    LTX_VIDEO_API_TOKEN: str = os.getenv("LTX_VIDEO_API_TOKEN", "")
    # When true, render deterministic Pillow/FFmpeg PPT-style slides locally.
    USE_MOCK_VIDEO: bool = os.getenv("USE_MOCK_VIDEO", "false").lower() == "true"
    # Generation defaults tuned for a free Colab T4.
    LTX_VIDEO_WIDTH: int = int(os.getenv("LTX_VIDEO_WIDTH", "704"))
    LTX_VIDEO_HEIGHT: int = int(os.getenv("LTX_VIDEO_HEIGHT", "480"))
    LTX_VIDEO_NUM_FRAMES: int = int(os.getenv("LTX_VIDEO_NUM_FRAMES", "121"))
    LTX_VIDEO_STEPS: int = int(os.getenv("LTX_VIDEO_STEPS", "28"))
    LTX_VIDEO_TIMEOUT: int = int(os.getenv("LTX_VIDEO_TIMEOUT", "900"))
    LTX_VIDEO_RETRIES: int = int(os.getenv("LTX_VIDEO_RETRIES", "2"))


settings = Settings()
