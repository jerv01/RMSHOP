import re
from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.db import models

DEFAULT_WHATSAPP_NUMBER = "573000000000"
DEFAULT_WHATSAPP_MESSAGE = (
    "Hola RM Shop, necesito ayuda con un cambio, garantía o devolución."
)


def normalize_whatsapp_number(raw: str) -> str:
    """Normaliza un número de WhatsApp a dígitos con indicativo de país (10 a 15 dígitos)."""
    cleaned = re.sub(r"[\s\-()]", "", (raw or "").strip())
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    if not cleaned.isdigit():
        raise ValidationError(
            "Ingresa un número de WhatsApp válido con indicativo de país (10 a 15 dígitos)."
        )
    if len(cleaned) == 10 and cleaned.startswith("3"):
        cleaned = f"57{cleaned}"
    if not (10 <= len(cleaned) <= 15):
        raise ValidationError(
            "Ingresa un número de WhatsApp válido con indicativo de país (10 a 15 dígitos)."
        )
    return cleaned


def format_display_number(digits: str) -> str:
    """Formatea los dígitos normalizados para lectura humana."""
    if digits.startswith("57") and len(digits) == 12:
        return f"+57 {digits[2:5]} {digits[5:8]} {digits[8:]}"
    return f"+{digits}"


def build_whatsapp_url(digits: str, message: str = "") -> str:
    """Construye una URL oficial de WhatsApp (https://wa.me/...) con mensaje opcional."""
    base = f"https://wa.me/{digits}"
    cleaned = (message or "").strip()
    return f"{base}?text={quote(cleaned)}" if cleaned else base


class LegalDocument(models.Model):
    """Documento legal público editable desde administración (HU-55, HU-56, HU-57)."""

    class Slug(models.TextChoices):
        DATA_POLICY = "datos-personales", "Política de Tratamiento de Datos Personales"
        TERMS = "terminos", "Términos y Condiciones"
        WARRANTY = "garantias", "Política de Garantías"

    WHATSAPP_SLUGS = frozenset({Slug.TERMS, Slug.WARRANTY})

    slug = models.CharField(max_length=40, unique=True, choices=Slug.choices)
    title = models.CharField(max_length=160)
    content = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        "users.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        db_table = "legal_documents"
        ordering = ["slug"]

    def __str__(self) -> str:
        return f"{self.slug}: {self.title}"


class PostSaleContact(models.Model):
    """Configuración única (singleton) del contacto de postventa por WhatsApp (HU-58)."""

    whatsapp_number = models.CharField(max_length=20)
    whatsapp_message = models.CharField(max_length=300, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        "users.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        db_table = "post_sale_contact"

    def __str__(self) -> str:
        return format_display_number(self.whatsapp_number)


def get_post_sale_contact() -> PostSaleContact:
    """Obtiene o crea la fila única de contacto postventa."""
    contact, _ = PostSaleContact.objects.get_or_create(
        pk=1,
        defaults={
            "whatsapp_number": DEFAULT_WHATSAPP_NUMBER,
            "whatsapp_message": DEFAULT_WHATSAPP_MESSAGE,
        },
    )
    return contact
