from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
_secret = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not _secret:
    import secrets

    _secret = secrets.token_urlsafe(48)
SECRET_KEY = _secret
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",") if h]
CSRF_TRUSTED_ORIGINS = [x for x in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if x]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
SITELOOM_DEMO = os.environ.get("SITELOOM_DEMO", "0") == "1" or bool(os.environ.get("CURSOR_APP_ID"))
if not DEBUG and os.environ.get("CURSOR_APP_ID"):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
if SITELOOM_DEMO:
    # The published host forwards the provider hostname, not only the public app address.
    ALLOWED_HOSTS = [
        "siteloom.apps.grok.bot",
        ".vercel.app",
        "127.0.0.1",
        "localhost",
        "testserver",
    ]
    if "https://siteloom.apps.grok.bot" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append("https://siteloom.apps.grok.bot")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "cabinet",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "cabinet.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "siteloom.urls"
WSGI_APPLICATION = "siteloom.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

def _ensure_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".siteloom-write"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _data_dir() -> Path:
    preferred = BASE_DIR / "var"
    if _ensure_writable_dir(preferred):
        return preferred
    fallback = Path("/tmp/siteloom")
    _ensure_writable_dir(fallback)
    _ensure_writable_dir(fallback / "static")
    return fallback


DATA_DIR = _data_dir()


def _database_from_url(url: str) -> dict:
    from urllib.parse import unquote, urlparse

    parsed = urlparse(url)
    if parsed.scheme in {"postgres", "postgresql"}:
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": (parsed.path or "/siteloom").lstrip("/"),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "127.0.0.1",
            "PORT": str(parsed.port or 5432),
        }
    if parsed.scheme == "sqlite":
        name = parsed.path or str(DATA_DIR / "siteloom.sqlite3")
        if name.startswith("//"):
            name = name[1:]
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": name, "OPTIONS": {"timeout": 30}}
    raise ValueError("DATABASE_URL должен быть sqlite или postgresql")


if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": _database_from_url(os.environ["DATABASE_URL"])}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": DATA_DIR / "siteloom.sqlite3",
            "OPTIONS": {"timeout": 30},
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "siteloom-auth",
    }
}
LOGIN_FAILURE_LIMIT = 8
LOGIN_IP_FAILURE_LIMIT = 30
LOGIN_FAILURE_WINDOW = 15 * 60
REGISTER_IP_LIMIT = 8
REGISTER_GLOBAL_LIMIT = 40
REGISTER_WINDOW = 60 * 60
LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = DATA_DIR / "static"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

PROFILES_DIR = Path(os.environ.get("PROFILES_DIR", BASE_DIR / "profiles"))
SNAPSHOT_DIR = Path(os.environ.get("SNAPSHOT_DIR", DATA_DIR / "snapshots"))
SNAPSHOT_TTL_DAYS = int(os.environ.get("SNAPSHOT_TTL_DAYS", "30"))
FIXTURES_DIR = BASE_DIR / "fixtures"
SITELOOM_INLINE_WORKER = os.environ.get("SITELOOM_INLINE_WORKER", "1") == "1"
PARSER_ISOLATE = os.environ.get("SITELOOM_PARSER_INLINE", "0") != "1"
SITELOOM_VERSION = "0.1.0"

_ensure_writable_dir(SNAPSHOT_DIR)
