"""Django 5 settings for SinoRus TradeLite Web."""
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from django.contrib.messages import constants as message_constants
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
try:
    load_dotenv(BASE_DIR / ".env")
except PermissionError:
    pass

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-sinorus-tradelite-secret-key")
DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() == "true"
ALLOWED_HOSTS = [h.strip() for h in os.getenv("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost,.run.app").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    # Project apps (10 apps matching Stages 2 & 3)
    "core",
    "accounts",
    "catalog",
    "procurement",
    "orders",
    "logistics",
    "documents",
    "comms",
    "finance",
    "admin_panel",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "sinorus_tradelite.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.navigation_context",
            ],
        },
    },
]

WSGI_APPLICATION = "sinorus_tradelite.wsgi.application"
ASGI_APPLICATION = "sinorus_tradelite.asgi.application"

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = os.getenv("USE_POSTGRES", "False").lower() == "true"
if DATABASE_URL:
    _parsed = urlparse(DATABASE_URL)
    _qs = parse_qs(_parsed.query)
    _sslmode = (_qs.get("sslmode") or [os.getenv("POSTGRES_SSLMODE", "require")])[0]
    _pg_options = {"sslmode": _sslmode} if _sslmode else {}
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(_parsed.path.lstrip("/")) or "neondb",
            "USER": unquote(_parsed.username or ""),
            "PASSWORD": unquote(_parsed.password or ""),
            "HOST": _parsed.hostname or "127.0.0.1",
            "PORT": str(_parsed.port or 5432),
            "OPTIONS": _pg_options,
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
        }
    }
elif USE_POSTGRES:
    _sslmode = os.getenv("POSTGRES_SSLMODE", "").strip()
    _pg_options = {"sslmode": _sslmode} if _sslmode else {}
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("POSTGRES_DB", "tradelite"),
            "USER": os.getenv("POSTGRES_USER", "tradelite"),
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", "tradelite_pass"),
            "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
            "PORT": os.getenv("POSTGRES_PORT", "5432"),
            "OPTIONS": _pg_options,
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = os.getenv("DJANGO_LANGUAGE_CODE", "ru")
LANGUAGES = [
    ("ru", "Русский"),
    ("zh-hans", "中文"),
    ("en", "English"),
]
TIME_ZONE = os.getenv("DJANGO_TIME_ZONE", "Europe/Moscow")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_ROOT.mkdir(parents=True, exist_ok=True)

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
GCS_BUCKET_NAME = os.getenv("GCS_BUCKET_NAME", "").strip()
GCS_PUBLIC_BASE_URL = os.getenv("GCS_PUBLIC_BASE_URL", "https://storage.googleapis.com").rstrip("/")
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024  # 20 MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024  # 20 MB

# Map Django message levels to Bootstrap 5 alert classes
MESSAGE_TAGS = {
    message_constants.DEBUG: "secondary",
    message_constants.INFO: "info",
    message_constants.SUCCESS: "success",
    message_constants.WARNING: "warning",
    message_constants.ERROR: "danger",
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Django REST Framework + JWT (for React Native mobile client integration)
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=12),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=14),
    "ROTATE_REFRESH_TOKENS": True,
}

CORS_ALLOW_ALL_ORIGINS = os.getenv("DJANGO_CORS_ALLOW_ALL", "True").lower() == "true"

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]
if not CSRF_TRUSTED_ORIGINS:
    _https = "https" + "://"
    _http = "http" + "://"
    for _h in ALLOWED_HOSTS:
        if _h == "*":
            continue
        if _h.startswith("."):
            CSRF_TRUSTED_ORIGINS.append(f"{_https}*{_h}")
        else:
            CSRF_TRUSTED_ORIGINS.append(f"{_https}{_h}")
            CSRF_TRUSTED_ORIGINS.append(f"{_http}{_h}:8000")

# ---------------------------------------------------------------------------
# N7 — Redis 7 Cache & Session Backend (RESP :6379)
# Uses Django 5 native RedisCache when REDIS_URL is set and `redis` is installed;
# falls back cleanly to LocMemCache for lightweight local/test runs.
# ---------------------------------------------------------------------------
import importlib.util as _importlib_util

REDIS_URL = os.getenv("REDIS_URL", "").strip()
_HAS_REDIS_PKG = bool(_importlib_util.find_spec("redis"))


def build_cache_config(redis_url: str = REDIS_URL, has_redis_pkg: bool = _HAS_REDIS_PKG) -> dict:
    if redis_url and has_redis_pkg:
        return {
            "default": {
                "BACKEND": "django.core.cache.backends.redis.RedisCache",
                "LOCATION": redis_url,
                "KEY_PREFIX": "tradelite",
                "TIMEOUT": 3600,
            }
        }
    return {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "sinorus-tradelite-local-cache",
            "KEY_PREFIX": "tradelite",
            "TIMEOUT": 3600,
        }
    }


CACHES = build_cache_config()

if REDIS_URL and _HAS_REDIS_PKG:
    SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
    SESSION_CACHE_ALIAS = "default"

# ---------------------------------------------------------------------------
# N5 — Celery 5 Async Task Queue (Broker & Result Backend on N7 Redis 7)
# Queues: default, translation, documents, notifications
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL or "redis://127.0.0.1:6379/1")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL or "redis://127.0.0.1:6379/2")
CELERY_TASK_ALWAYS_EAGER = os.getenv(
    "CELERY_TASK_ALWAYS_EAGER",
    "False" if (REDIS_URL and _HAS_REDIS_PKG) else "True",
).lower() == "true"
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_DEFAULT_RETRY_DELAY = 15
CELERY_TASK_MAX_RETRIES = 3
CELERY_TASK_ROUTES = {
    "comms.tasks.translate_message_async": {"queue": "translation"},
    "comms.tasks.dispatch_push_notification_async": {"queue": "notifications"},
    "documents.tasks.generate_order_pdf_document_async": {"queue": "documents"},
    "finance.tasks.refresh_fx_rates_cache_async": {"queue": "default"},
}

# ---------------------------------------------------------------------------
# N9 — Firebase Cloud Messaging (FCM HTTP v1 API over HTTPS :443)
# ---------------------------------------------------------------------------
FCM_PROJECT_ID = os.getenv("FCM_PROJECT_ID", "").strip()
FCM_API_URL = os.getenv("FCM_API_URL", "").strip()
FCM_ACCESS_TOKEN = os.getenv("FCM_ACCESS_TOKEN", "").strip()
FCM_SERVICE_ACCOUNT_FILE = os.getenv(
    "FCM_SERVICE_ACCOUNT_FILE",
    os.getenv("GOOGLE_APPLICATION_CREDENTIALS", ""),
).strip()

# ---------------------------------------------------------------------------
# N10 — 1C:Enterprise ERP Integration (REST/JSON over TLS 1.3 :443)
# ---------------------------------------------------------------------------
ERP_1C_BASE_URL = os.getenv("ERP_1C_BASE_URL", "").strip()
ERP_1C_USERNAME = os.getenv("ERP_1C_USERNAME", "").strip()
ERP_1C_PASSWORD = os.getenv("ERP_1C_PASSWORD", "").strip()
ERP_1C_API_TOKEN = os.getenv("ERP_1C_API_TOKEN", "").strip()

# ---------------------------------------------------------------------------
# N11 — External Payment Gateway & HMAC-SHA256 Webhook (PCI-DSS, HTTPS :443)
# ---------------------------------------------------------------------------
PAYMENT_GATEWAY_API_URL = os.getenv("PAYMENT_GATEWAY_API_URL", "").strip()
PAYMENT_GATEWAY_API_KEY = os.getenv("PAYMENT_GATEWAY_API_KEY", "").strip()
PAYMENT_GATEWAY_WEBHOOK_SECRET = os.getenv(
    "PAYMENT_GATEWAY_WEBHOOK_SECRET",
    "dev-tradelite-payment-webhook-secret",
).strip()

