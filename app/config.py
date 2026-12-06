"""Application configuration for JobSaarthi."""

from __future__ import annotations

import os
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _load_or_create_dev_secret(data_dir: Path) -> str:
    """Persist a random dev secret locally so restarts keep dev sessions valid."""
    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / ".dev_secret"
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            return stored
    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    return generated


@dataclass(frozen=True)
class Settings:
    app_env: str
    app_secret_key: str
    host: str
    port: int
    otp_delivery_mode: str
    otp_expiry_seconds: int
    otp_resend_cooldown_seconds: int
    otp_max_attempts: int
    fast2sms_api_key: str
    gemini_api_key: str
    gemini_model: str
    ai_rate_limit_per_minute: int
    db_backend: str
    sqlite_db_path: Path
    firebase_service_account_path: str
    firebase_project_id: str
    firebase_service_account_json: str = ""
    is_vercel: bool = False

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


def get_settings() -> Settings:
    is_vercel = bool(os.getenv("VERCEL", "").strip())
    app_env = os.getenv("APP_ENV", "development").strip() or "development"
    sqlite_rel = os.getenv("SQLITE_DB_PATH", "data/jobsaarthi.db").strip() or "data/jobsaarthi.db"
    sqlite_path = Path(sqlite_rel)
    if not sqlite_path.is_absolute():
        if is_vercel:
            sqlite_path = Path(tempfile.gettempdir()) / sqlite_path.name
        else:
            sqlite_path = BASE_DIR / sqlite_path

    raw_secret = os.getenv("APP_SECRET_KEY", "").strip()
    if app_env.lower() == "production":
        if not raw_secret or raw_secret == "change-this-to-a-long-random-secret-in-production":
            raise RuntimeError("APP_SECRET_KEY must be set to a strong random secret in production.")
        secret_key = raw_secret
    else:
        if not raw_secret or raw_secret == "change-this-to-a-long-random-secret-in-production":
            secret_key = _load_or_create_dev_secret(sqlite_path.parent)
        else:
            secret_key = raw_secret

    return Settings(
        app_env=app_env,
        app_secret_key=secret_key,
        host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=int(os.getenv("PORT", "8000")),
        otp_delivery_mode=os.getenv("OTP_DELIVERY_MODE", "dev").strip().lower() or "dev",
        otp_expiry_seconds=max(60, int(os.getenv("OTP_EXPIRY_SECONDS", "300"))),
        otp_resend_cooldown_seconds=max(15, int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "60"))),
        otp_max_attempts=max(3, int(os.getenv("OTP_MAX_ATTEMPTS", "5"))),
        fast2sms_api_key=os.getenv("FAST2SMS_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.7-flash").strip() or "gemini-3.7-flash",
        ai_rate_limit_per_minute=max(3, int(os.getenv("AI_RATE_LIMIT_PER_MINUTE", "15"))),
        db_backend=os.getenv("DB_BACKEND", "sqlite").strip().lower() or "sqlite",
        sqlite_db_path=sqlite_path,
        firebase_service_account_path=os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", "").strip(),
        firebase_service_account_json=os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip(),
        firebase_project_id=os.getenv("FIREBASE_PROJECT_ID", "").strip(),
        is_vercel=is_vercel,
    )
