import ipaddress
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PRIVATE = Path(os.environ["PAZUANI_RUNTIME"]).resolve() / "private"
SECRET_KEY = (PRIVATE / "django.key").read_text().strip()
GATEWAY_KEY = (PRIVATE / "wiki-gateway.key").read_text().strip()
if len(SECRET_KEY) < 50 or len(GATEWAY_KEY) < 50:
    raise ValueError("Missing portal secrets")
GAME = json.loads((PRIVATE / "listeners.json").read_text(encoding="utf-8-sig"))
if not ipaddress.ip_address(GAME["bind"]).is_loopback:
    raise ValueError("The internal game listener must use loopback")
ALLOWED_HOSTS = [urlsplit(GAME["public_origin"]).hostname]
mysql = json.loads((PRIVATE / "mysql.json").read_text(encoding="utf-8-sig"))
options = {"charset": "utf8mb4", "connect_timeout": 8}
if mysql["host"] not in ("127.0.0.1", "::1"):
    options.update(ssl={"ca": str(PRIVATE / "mysql-ca.pem")}, ssl_mode="VERIFY_IDENTITY")
DATABASES = {"default": {
    "ENGINE": "django.db.backends.mysql", "NAME": "pazuani-wiki", "USER": mysql["user"],
    "HOST": mysql["host"], "PORT": mysql.get("port", 3306), "OPTIONS": options,
    "PASSWORD": (PRIVATE / "mysql-password.txt").read_text(encoding="utf-8-sig").rstrip("\r\n"),
    "CONN_MAX_AGE": 60, "CONN_HEALTH_CHECKS": True,
}}
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "django.contrib.sites", "django.contrib.humanize", "mptt", "sekizai", "wiki",
]
SITE_ID = 1
ROOT_URLCONF = "game.admin.portal.urls"
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "game.admin.portal.views.restrict_wiki",
]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
              "DIRS": [ROOT / "templates"], "APP_DIRS": True, "OPTIONS": {"context_processors": [
                  "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
                  "django.contrib.messages.context_processors.messages", "sekizai.context_processors.sekizai",
              ]}}]
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
STATIC_URL = "/admin/static/"
STATIC_ROOT = PRIVATE.parent / "wiki-static"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_NAME = "__Host-pazuani"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_NAME = "__Host-pazuani-csrf"
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
WIKI_ACCOUNT_HANDLING = False
WIKI_ANONYMOUS = WIKI_ANONYMOUS_WRITE = WIKI_ANONYMOUS_CREATE = False
LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = LOGOUT_REDIRECT_URL = "/admin/"
AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation." + name} for name in (
    "UserAttributeSimilarityValidator", "MinimumLengthValidator", "CommonPasswordValidator", "NumericPasswordValidator")]
