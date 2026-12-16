"""
GPP Plataform 2.0 — Development Settings
Ativa DEBUG, relaxa CORS e usa cache local.

FASE-0: SESSION_COOKIE_SECURE e CSRF_COOKIE_SECURE explicitamente False
        para funcionar em HTTP (localhost). Não alterar para True em dev
        — quebra o fluxo de sessão sem HTTPS.
"""

from .base import *  # noqa
from .base import INSTALLED_APPS, MIDDLEWARE, env  # noqa: F401

DEBUG = True

ALLOWED_HOSTS = ["*"]

# Em dev, aceita todas as origens CORS
CORS_ALLOW_ALL_ORIGINS = True

# O cache geral continua local. Tokens CargaRH usam Memcached para que Django,
# Celery worker e Celery beat compartilhem a mesma credencial temporária.
CARGARH_TOKEN_CACHE_ALIAS = "cargarh_tokens"
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "gpp-dev-cache",
    },
    CARGARH_TOKEN_CACHE_ALIAS: {
        "BACKEND": "django.core.cache.backends.memcached.PyMemcacheCache",
        "LOCATION": env("MEMCACHED_LOCATION", default="127.0.0.1:11211"),
        "TIMEOUT": 3600,
        "BINARY": True,
        "OPTIONS": {
            "no_delay": True,
        },
    },
}

# ─── Cookie / CSRF — HTTP local ──────────────────────────────────────────────────
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False  # False obrigatório em HTTP
CSRF_COOKIE_SECURE = False  # False obrigatório em HTTP

# CSRF_TRUSTED_ORIGINS sobrescreve o default do base.py para dev
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

# ─── Debug Toolbar ────────────────────────────────────────────────────────────────
INSTALLED_APPS += [
    "debug_toolbar",
]

MIDDLEWARE += [
    "debug_toolbar.middleware.DebugToolbarMiddleware",
]

INTERNAL_IPS = ["127.0.0.1"]
