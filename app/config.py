from __future__ import annotations

from functools import cached_property
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: str = Field(alias="BOT_TOKEN")
    bot_username: str = Field(default="", alias="BOT_USERNAME")
    admin_ids_raw: str = Field(default="", alias="ADMIN_IDS")
    owner_id: int = Field(default=0, alias="OWNER_ID")

    database_url: str = Field(alias="DATABASE_URL")
    redis_url: str = Field(alias="REDIS_URL")

    webhook_url: str = Field(default="", alias="WEBHOOK_URL")
    webhook_secret: str = Field(default="", alias="WEBHOOK_SECRET")
    port: int = Field(default=10000, alias="PORT")
    app_mode: str = Field(default="webhook", alias="APP_MODE")

    quiz_channel_id: int = Field(default=0, alias="QUIZ_CHANNEL_ID")
    main_channel_id: int = Field(default=0, alias="MAIN_CHANNEL_ID")
    contest_announce_channel_id: int = Field(default=0, alias="CONTEST_ANNOUNCE_CHANNEL_ID")
    timezone: str = Field(default="Asia/Tashkent", alias="TIMEZONE")
    scheduler_interval: int = Field(default=10, alias="SCHEDULER_INTERVAL_SECONDS")
    max_txt_bytes: int = Field(default=1_000_000, alias="MAX_TXT_BYTES")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    environment: str = Field(default="production", alias="ENVIRONMENT")

    @property
    def admin_ids(self) -> set[int]:
        values: set[int] = set()
        raw = self.admin_ids_raw.replace(";", ",")
        for item in raw.split(","):
            item = item.strip()
            if item.isdigit():
                values.add(int(item))
        if self.owner_id:
            values.add(self.owner_id)
        return values

    @property
    def normalized_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+asyncpg://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def effective_announcement_channel_id(self) -> int:
        """Preferred channel for public contest announcements."""
        return self.contest_announce_channel_id or self.main_channel_id

    @cached_property
    def public_base_url(self) -> str:
        # Render automatically exposes RENDER_EXTERNAL_URL. WEBHOOK_URL overrides it.
        import os
        return (self.webhook_url or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")


settings = Settings()
