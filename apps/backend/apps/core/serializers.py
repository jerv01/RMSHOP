from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import INSTAGRAM_LABEL, SiteConfig, normalize_instagram_url


class InstagramLinkSerializer(serializers.Serializer):
    url = serializers.URLField()
    label = serializers.CharField()


class SiteConfigSerializer(serializers.ModelSerializer):
    instagram = serializers.SerializerMethodField()

    class Meta:
        model = SiteConfig
        fields = ["instagram", "updated_at"]

    @extend_schema_field(InstagramLinkSerializer)
    def get_instagram(self, obj: SiteConfig) -> dict:
        return {"url": obj.instagram_url, "label": INSTAGRAM_LABEL}


class AdminSiteConfigUpdateSerializer(serializers.Serializer):
    instagram_url = serializers.CharField(
        max_length=255,
        error_messages={
            "required": "Ingresa la URL del perfil de Instagram.",
            "blank": "Ingresa la URL del perfil de Instagram.",
            "max_length": "La URL de Instagram es demasiado larga.",
        },
    )

    def validate_instagram_url(self, value: str) -> str:
        try:
            return normalize_instagram_url(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0]) from exc
