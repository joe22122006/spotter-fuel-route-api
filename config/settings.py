"""Django settings for the fuel route planner. Everything configurable comes from environment variables."""
import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path):
    """Tiny .env reader so local runs need no extra package."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            value = value.split(" #", 1)[0]
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


# Safe by default: debug is off and only local hosts are allowed unless .env says otherwise.
# Secrets (DJANGO_SECRET_KEY, ORS_API_KEY) come only from the environment or .env, never from the repo.
DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or (
    "dev-only-not-secret-change-me" if DEBUG else get_random_secret_key()
)
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "stations",
    "planner",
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
]

ROOT_URLCONF = "config.urls"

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
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("SQLITE_PATH", BASE_DIR / "db.sqlite3"),
    }
}

CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": os.environ["REDIS_URL"]}
        if os.environ.get("REDIS_URL")
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "fuel-planner"}
    )
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
# Map tile servers need to see which site asks for tiles.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer",
                                 "rest_framework.renderers.BrowsableAPIRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": os.environ.get("RATE_LIMIT", "120/min")},
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Fuel Route Planner API",
    "DESCRIPTION": "Route across the USA with the cheapest fuel stops for a 500-mile-range, 10-mpg truck.",
    "VERSION": "1.0.0",
}

# --- Fuel planner ---
FUEL_PRICES_CSV = os.environ.get("FUEL_PRICES_CSV", str(BASE_DIR / "data" / "fuel-prices.csv"))
PLACES_CSV = os.environ.get("PLACES_CSV", str(BASE_DIR / "data" / "us_places.csv"))
EXTRA_PLACES_CSV = os.environ.get("EXTRA_PLACES_CSV", str(BASE_DIR / "data" / "extra_places.csv"))
EXIT_POINTS_CSV = os.environ.get("EXIT_POINTS_CSV", str(BASE_DIR / "data" / "exit_points.csv"))

ROUTING = {
    # "auto": OpenRouteService when ORS_API_KEY is set, else the public OSRM server.
    "PROVIDER": os.environ.get("ROUTING_PROVIDER", "auto"),
    "ORS_API_KEY": os.environ.get("ORS_API_KEY", ""),
    "ORS_BASE_URL": os.environ.get("ORS_BASE_URL", "https://api.heigit.org/openrouteservice"),
    "ORS_PROFILE": os.environ.get("ORS_PROFILE", "driving-hgv"),
    "OSRM_BASE_URL": os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org"),
    "FALLBACK_TO_OSRM": env_bool("ROUTING_FALLBACK", True),
    "TIMEOUT_SECONDS": float(os.environ.get("ROUTING_TIMEOUT", "20")),
    "CACHE_SECONDS": int(os.environ.get("ROUTE_CACHE_SECONDS", str(24 * 3600))),
}

PLANNER = {
    "RANGE_MILES": 500.0,
    "MPG": 10.0,
    "CORRIDOR_MILES": float(os.environ.get("CORRIDOR_MILES", "10")),
    "DEFAULT_STOP_COST": float(os.environ.get("DEFAULT_STOP_COST", "15")),
}
