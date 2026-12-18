from functools import lru_cache
from pydantic import BaseModel
from dotenv import load_dotenv
import os

load_dotenv()

class Settings(BaseModel):
    app_env: str = os.getenv("APP_ENV", "development")
    app_secret: str = os.getenv("APP_SECRET", "dev-only-change-me")
    app_encryption_key: str = os.getenv("APP_ENCRYPTION_KEY", "")
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "dev-admin-key")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_text_model: str = os.getenv("GROQ_TEXT_MODEL", "openai/gpt-oss-20b")
    groq_vision_model: str = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
    groq_daily_budget: int = int(os.getenv("GROQ_DAILY_BUDGET", "500"))
    meta_app_secret: str = os.getenv("META_APP_SECRET", "")
    meta_verify_token: str = os.getenv("META_VERIFY_TOKEN", "change-me")
    meta_graph_version: str = os.getenv("META_GRAPH_VERSION", "v27.0")
    instagram_mode: str = os.getenv("INSTAGRAM_MODE", "demo")
    allow_live_send: bool = os.getenv("ALLOW_LIVE_SEND", "false").lower() == "true"
    default_min_comment_interval_seconds: int = int(os.getenv("DEFAULT_MIN_COMMENT_INTERVAL_SECONDS", "3600"))
    default_min_reply_interval_seconds: int = int(os.getenv("DEFAULT_MIN_REPLY_INTERVAL_SECONDS", "30"))
    max_actions_per_account_per_day: int = int(os.getenv("MAX_ACTIONS_PER_ACCOUNT_PER_DAY", "20"))
    memory_refresh_every_interactions: int = int(os.getenv("MEMORY_REFRESH_EVERY_INTERACTIONS", "12"))
    memory_max_facts: int = int(os.getenv("MEMORY_MAX_FACTS", "40"))

@lru_cache
def get_settings():
    return Settings()

settings = get_settings()
