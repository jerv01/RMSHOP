"""Configuración base de RM Shop.

Todas las variables de entorno se leen en este archivo; `local.py` y `production.py`
solo ajustan el comportamiento según el entorno.
"""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if value is None or (required and value == ""):
        raise ImproperlyConfigured(
            f"Falta la variable de entorno {name}. "
            "Copia apps/backend/.env.example a apps/backend/.env y complétala."
        )
    return value


def env_bool(name: str, default: bool = False) -> bool:
    return env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


# Núcleo
SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

# Sin admin, auth, sessions ni messages: la API se autentica solo con token Bearer de Clerk
# y el panel de administración vive en el frontend.
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.users",
    "apps.catalog",
    "apps.inventory",
    "apps.notifications",
    "apps.cart",
    "apps.shipping",
    "apps.orders",
    "apps.payments",
    "apps.chatbot",
    "apps.legal",
]

AUTH_USER_MODEL = "users.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
            ],
        },
    },
]

DATABASES = {"default": dj_database_url.parse(env("DATABASE_URL", required=True))}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Internacionalización
LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

# Archivos estáticos (servidos por WhiteNoise)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Archivos de medios subidos por usuarios
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {
        "BACKEND": env(
            "DEFAULT_FILE_STORAGE_BACKEND",
            "django.core.files.storage.FileSystemStorage",
        ),
    },
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if not DEBUG
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        ),
    },
}

# CORS y CSRF
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
# Sin efecto mientras no exista el middleware CSRF; se conserva por la arquitectura (sección 8.4).
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Django REST Framework: seguro por defecto; las vistas públicas declaran AllowAny.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.users.authentication.ClerkAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "UNAUTHENTICATED_USER": None,
    "UNAUTHENTICATED_TOKEN": None,
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # Límites por alcance para endpoints sensibles (arquitectura §9, ScopedRateThrottle).
    "DEFAULT_THROTTLE_RATES": {
        "checkout": "10/min",
        "payments": "10/min",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "RM Shop API",
    "DESCRIPTION": "API REST de la tienda en línea RM Shop",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SECURITY": [{"BearerAuth": []}],
    "APPEND_COMPONENTS": {
        "securitySchemes": {
            "BearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
                "description": ("Token JWT de sesión de Clerk. Pega aquí el token (sin 'Bearer')."),
            }
        }
    },
}

# Clerk: pueden quedar vacías; solo fallan las rutas que las necesitan.
CLERK_SECRET_KEY = env("CLERK_SECRET_KEY", "")
CLERK_WEBHOOK_SECRET = env("CLERK_WEBHOOK_SECRET", "")
CLERK_AUTHORIZED_PARTIES = env_list("CLERK_AUTHORIZED_PARTIES")
CLERK_JWT_KEY = env("CLERK_JWT_KEY", "")

# URL pública del frontend; arma el enlace de las invitaciones de administrador.
FRONTEND_BASE_URL = env("FRONTEND_BASE_URL", "http://localhost:5173")

# MercadoPago (Orders API). El access token es privado y solo vive en el backend;
# si falta, solo fallan las rutas de pago (503).
MERCADOPAGO_ACCESS_TOKEN = env("MERCADOPAGO_ACCESS_TOKEN", "")
MERCADOPAGO_API_BASE_URL = env("MERCADOPAGO_API_BASE_URL", "https://api.mercadopago.com")
# Menor que el límite de 5 s para iniciar el pago.
MERCADOPAGO_TIMEOUT_SECONDS = float(env("MERCADOPAGO_TIMEOUT_SECONDS", "4"))
# A dónde vuelve el cliente tras pagar con PSE. MercadoPago solo acepta URLs públicas https;
# en local usa un túnel (o cualquier https y abre /pedidos/<n> a mano).
MERCADOPAGO_CALLBACK_BASE_URL = env("MERCADOPAGO_CALLBACK_BASE_URL", "") or FRONTEND_BASE_URL
# Clave secreta de webhooks (panel de MercadoPago > Webhooks); valida x-signature.
MERCADOPAGO_WEBHOOK_SECRET = env("MERCADOPAGO_WEBHOOK_SECRET", "")
# Secreto que pg_cron envía en X-Cron-Secret a /internal/run-scheduled-tasks.
CRON_SECRET = env("CRON_SECRET", "")

# Correo
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "25"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "RM Shop <no-reply@rmshop.local>")
RESEND_API_KEY = env("RESEND_API_KEY", "")

# Supabase Storage (API compatible con S3) para las imágenes de productos en producción.
# En local quedan vacías y se usa el disco (MEDIA_ROOT).
SUPABASE_S3_BUCKET = env("SUPABASE_S3_BUCKET", "")
SUPABASE_S3_ENDPOINT = env("SUPABASE_S3_ENDPOINT", "")
SUPABASE_S3_REGION = env("SUPABASE_S3_REGION", "")
SUPABASE_S3_ACCESS_KEY_ID = env("SUPABASE_S3_ACCESS_KEY_ID", "")
SUPABASE_S3_SECRET_ACCESS_KEY = env("SUPABASE_S3_SECRET_ACCESS_KEY", "")
# Dominio público de los archivos, sin https://: <ref>.supabase.co/storage/v1/object/public/<bucket>
SUPABASE_PUBLIC_MEDIA_DOMAIN = env("SUPABASE_PUBLIC_MEDIA_DOMAIN", "")

# Chatbot con Gemini. Si falta la clave, solo falla el chatbot (503).
GEMINI_API_KEY = env("GEMINI_API_KEY", "")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-2.5-flash")
# Tiempo máximo de toda la respuesta, incluidas las rondas de herramientas.
GEMINI_TIMEOUT_SECONDS = float(env("GEMINI_TIMEOUT_SECONDS", "30"))
# Límite de uso por cliente y por día local; se reinicia a medianoche.
CHATBOT_DAILY_LIMIT = int(env("CHATBOT_DAILY_LIMIT", "20"))
CHATBOT_MAX_MESSAGE_CHARS = 500
CHATBOT_MAX_HISTORY = 10
