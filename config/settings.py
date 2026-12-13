"""
Django settings for Bitcoin Futures Quantitative Trading Adviser.
Phase 1 – Functional MVP.
"""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-change-me-in-production-please-use-env")

DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "adviser",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Application-specific settings
# ---------------------------------------------------------------------------
TRADING_ADVISER = {
    "DEFAULT_EXCHANGE": "binanceusdm",
    "FALLBACK_EXCHANGE": "bybit",
    "SYMBOL": "BTC/USDT:USDT",
    "TIMEFRAMES": ["15m", "1h", "4h", "1d"],
    "OHLCV_LIMIT": 300,
    "REQUEST_TIMEOUT": 15,
    "MAX_RETRIES": 3,
    "CACHE_SECONDS": 30,
    # Risk defaults
    "DEFAULT_ACCOUNT_EQUITY": 10000.0,
    "DEFAULT_RISK_PER_TRADE": 0.01,
    "DEFAULT_MAX_LEVERAGE": 10,
    "DEFAULT_FEE_RATE": 0.0004,
    "DEFAULT_SLIPPAGE": 0.0005,
    # Signal scoring weights (initial hypothesis)
    "WEIGHTS": {
        "higher_tf_trend": 0.25,
        "momentum": 0.15,
        "volume_vwap": 0.15,
        "derivatives": 0.20,
        "orderbook_liquidity": 0.15,
        "volatility_regime": 0.10,
    },
    "ATR_SL_MULTIPLIER": 1.5,
    "ATR_TP_MULTIPLIER": 3.0,
}
