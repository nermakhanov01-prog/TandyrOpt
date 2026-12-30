from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_INSECURE_MARKERS = ("change_me", "secret", "dev_only", "example", "default")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"

    # Database
    database_url: str = (
        "postgresql+asyncpg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt"
    )
    database_sync_url: str = (
        "postgresql+psycopg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt"
    )

    # Cryptography & sessions
    secret_key: str = "change_me_local_dev_secret_key_must_be_replaced_in_production_64chars"
    token_pepper: str = "change_me_local_dev_token_pepper_must_be_replaced_in_production_64"
    csrf_secret: str = "change_me_local_dev_csrf_secret_must_be_replaced_in_production_64"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    customer_session_expire_hours: int = 24
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    staff_cookie_name: str = "tandyr_staff_session"
    staff_refresh_cookie_name: str = "tandyr_staff_refresh"
    customer_cookie_name: str = "tandyr_cust_session"
    staff_csrf_cookie_name: str = "tandyr_staff_csrf"
    customer_csrf_cookie_name: str = "tandyr_cust_csrf"

    # External Auth Service (RS256 JWKS)
    auth_mode: Literal["local", "external", "hybrid"] = "hybrid"
    auth_service_base_url: str = "http://host.docker.internal:8001"
    auth_service_jwks_url: str = "http://host.docker.internal:8001/.well-known/jwks.json"
    auth_service_issuer: str = "auth-service"
    auth_service_audience: str = "tandyropt"
    jwks_cache_ttl_seconds: int = 300

    # CORS & public URL
    app_public_url: str = "http://localhost:3020"
    cors_origins: str = "http://localhost:3020"

    # Tenant defaults
    default_timezone: str = "Asia/Almaty"
    default_currency: str = "KZT"
    default_locale: Literal["ru", "kk"] = "ru"
    default_order_cutoff_time: str = "21:00"

    # Request & rate limits
    max_json_body_bytes: int = Field(default=1_048_576, ge=1024)
    max_upload_body_bytes: int = Field(default=10_485_760, ge=1024)
    rate_limit_customer_token_per_min: int = Field(default=10, ge=1)
    rate_limit_step_up_per_5min: int = Field(default=5, ge=1)
    rate_limit_auth_login_per_min: int = Field(default=15, ge=1)
    # CIDRs of reverse proxies allowed to supply X-Forwarded-For.
    trusted_proxies: str = "127.0.0.1/32,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    enable_scheduler: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def validate_production_fail_fast(self) -> Settings:
        if self.environment != "production":
            return self

        errors: list[str] = []
        if self.debug:
            errors.append("DEBUG must be false in production.")
        if not self.cookie_secure:
            errors.append("COOKIE_SECURE must be true in production.")
        if "*" in self.cors_origin_list:
            errors.append("CORS_ORIGINS must not contain '*' in production.")

        for field_name in ("secret_key", "token_pepper", "csrf_secret"):
            val = getattr(self, field_name)
            lower_val = val.lower()
            if len(val) < 32 or any(marker in lower_val for marker in DEFAULT_INSECURE_MARKERS):
                errors.append(
                    f"{field_name.upper()} must be a strong >=32-char secret without default markers in production."
                )

        if "change_me" in self.database_url.lower():
            errors.append("DATABASE_URL contains default placeholder credentials in production.")

        if not self.app_public_url.startswith("https://"):
            errors.append("APP_PUBLIC_URL must be an https:// URL in production.")

        if errors:
            raise ValueError("Production fail-fast configuration error: " + " ".join(errors))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
