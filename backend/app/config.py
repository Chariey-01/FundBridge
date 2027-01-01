import os
from datetime import timedelta


def database_url_from_env():
    """Return DATABASE_URL, rewriting legacy postgres:// URLs for psycopg v3."""
    url = os.environ.get("DATABASE_URL") or ""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url or None


def frontend_origins_from_env():
    raw = os.environ.get("FRONTEND_ORIGINS") or os.environ.get("FRONTEND_ORIGIN") or ""
    return [part.strip() for part in raw.split(",") if part.strip()]


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
    # Local development may use SQLite. Production never falls back to it: validate() refuses to boot.
    SQLALCHEMY_DATABASE_URI = database_url_from_env() or "sqlite:///fundbridge.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    DEBUG = False
    FRONTEND_ORIGINS = frontend_origins_from_env()
    FRONTEND_ORIGIN = FRONTEND_ORIGINS[0] if FRONTEND_ORIGINS else None
    PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID")
    PAYPAL_CLIENT_SECRET = os.environ.get("PAYPAL_CLIENT_SECRET")
    PAYPAL_BASE_URL = os.environ.get("PAYPAL_BASE_URL", "https://api-m.sandbox.paypal.com")
    PAYPAL_WEBHOOK_ID = os.environ.get("PAYPAL_WEBHOOK_ID")
    PAYOUT_PROVIDER = os.environ.get("PAYOUT_PROVIDER", "simulator")
    DEMO_MODE = os.environ.get("DEMO_MODE", "false").lower() == "true"

    @classmethod
    def validate(cls):
        production = os.environ.get("FLASK_ENV") == "production" or os.environ.get("FUNDBRIDGE_ENV") == "production"
        # Vercel sets VERCEL=1 for every build and runtime. Do not boot a sqlite fallback there.
        hosted = production or os.environ.get("VERCEL") == "1"
        if not hosted:
            return
        secret = os.environ.get("SECRET_KEY") or ""
        jwt_secret = os.environ.get("JWT_SECRET_KEY") or ""
        if not secret or not jwt_secret:
            raise RuntimeError("SECRET_KEY and JWT_SECRET_KEY are required in production or on Vercel")
        if len(secret) < 32 or len(jwt_secret) < 32:
            raise RuntimeError("SECRET_KEY and JWT_SECRET_KEY must be at least 32 characters in production or on Vercel")
        if not frontend_origins_from_env():
            raise RuntimeError("FRONTEND_ORIGIN or FRONTEND_ORIGINS is required in production or on Vercel")
        url = os.environ.get("DATABASE_URL") or ""
        if not url.startswith("postgres"):
            raise RuntimeError("DATABASE_URL must be a PostgreSQL URL in production or on Vercel; SQLite is not allowed")
