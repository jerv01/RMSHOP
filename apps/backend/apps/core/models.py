import re
from urllib.parse import urlparse

from django.core.exceptions import ValidationError
from django.db import models

DEFAULT_INSTAGRAM_URL = "https://www.instagram.com/rmshop/"
INSTAGRAM_LABEL = "Instagram de RM"
_INSTAGRAM_RESERVED_PATHS = frozenset(
    {"p", "reel", "reels", "stories", "explore", "accounts", "direct"}
)
_INSTAGRAM_HANDLE_RE = re.compile(r"^/([A-Za-z0-9](?:[A-Za-z0-9._]{0,28}[A-Za-z0-9_])?)/?$")
_INVALID_INSTAGRAM_MSG = (
    "Ingresa una URL válida de perfil de Instagram (ejemplo: https://www.instagram.com/rmshop/)."
)


def normalize_instagram_url(raw: str) -> str:
    """Valida que la URL sea exclusivamente un perfil público de Instagram y la normaliza."""
    parsed = urlparse((raw or "").strip())
    if (
        parsed.scheme != "https"
        or parsed.netloc.lower() not in {"instagram.com", "www.instagram.com"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValidationError(_INVALID_INSTAGRAM_MSG)

    match = _INSTAGRAM_HANDLE_RE.match(parsed.path)
    if not match:
        raise ValidationError(_INVALID_INSTAGRAM_MSG)

    handle = match.group(1)
    if ".." in handle or handle.lower() in _INSTAGRAM_RESERVED_PATHS:
        raise ValidationError(_INVALID_INSTAGRAM_MSG)

    return f"https://www.instagram.com/{handle}/"


class SiteConfig(models.Model):
    """Configuración pública global (singleton) del sitio, incluyendo Instagram de RM (HU-64)."""

    instagram_url = models.CharField(max_length=255)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        "users.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        db_table = "site_config"

    def __str__(self) -> str:
        return self.instagram_url


def get_site_config() -> SiteConfig:
    """Obtiene o crea la fila única de configuración pública del sitio."""
    config, _ = SiteConfig.objects.get_or_create(
        pk=1,
        defaults={"instagram_url": DEFAULT_INSTAGRAM_URL},
    )
    return config
