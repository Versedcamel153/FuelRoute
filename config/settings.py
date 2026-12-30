import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "local-development-only-not-for-deployment")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
ROOT_URLCONF = "config.urls"
INSTALLED_APPS = ["planner"]
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware"]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "route-cache", "TIMEOUT": 3600, "OPTIONS": {"MAX_ENTRIES": 64}}}
FUEL_CSV = Path(os.getenv("FUEL_CSV", BASE_DIR / "data/fuel-prices-for-be-assessment.csv"))
STATION_COORDINATES_CSV = Path(os.getenv("STATION_COORDINATES_CSV", BASE_DIR / "data/station-coordinates.csv"))
OSRM_BASE_URL = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
