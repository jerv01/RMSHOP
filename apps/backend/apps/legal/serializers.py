from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import (
    LegalDocument,
    PostSaleContact,
    build_whatsapp_url,
    format_display_number,
    normalize_whatsapp_number,
)


class PostSaleContactSerializer(serializers.ModelSerializer):
    display_number = serializers.SerializerMethodField()
    whatsapp_url = serializers.SerializerMethodField()

    class Meta:
        model = PostSaleContact
        fields = [
            "whatsapp_number",
            "display_number",
            "whatsapp_url",
            "whatsapp_message",
            "updated_at",
        ]

    @extend_schema_field(serializers.CharField())
    def get_display_number(self, obj: PostSaleContact) -> str:
        return format_display_number(obj.whatsapp_number)

    @extend_schema_field(serializers.URLField())
    def get_whatsapp_url(self, obj: PostSaleContact) -> str:
        return build_whatsapp_url(obj.whatsapp_number, obj.whatsapp_message)


class PostSaleContactUpdateSerializer(serializers.Serializer):
    whatsapp_number = serializers.CharField(
        required=False,
        max_length=25,
        allow_blank=False,
        error_messages={
            "blank": (
                "Ingresa un número de WhatsApp válido con indicativo de país (10 a 15 dígitos)."
            ),
            "max_length": "El número de WhatsApp no puede superar 25 caracteres.",
        },
    )
    whatsapp_message = serializers.CharField(required=False, max_length=300, allow_blank=True)

    def validate_whatsapp_number(self, value: str) -> str:
        try:
            return normalize_whatsapp_number(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0]) from exc

    def validate_whatsapp_message(self, value: str) -> str:
        return value.strip()

    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError(
                "Envía al menos el número o el mensaje de WhatsApp para actualizar."
            )
        return attrs


class PublicLegalDocumentSerializer(serializers.ModelSerializer):
    post_sale_contact = serializers.SerializerMethodField()

    class Meta:
        model = LegalDocument
        fields = ["slug", "title", "content", "updated_at", "post_sale_contact"]

    @extend_schema_field(PostSaleContactSerializer(allow_null=True))
    def get_post_sale_contact(self, obj: LegalDocument) -> dict | None:
        # AC-HU-58-3: WhatsApp solo se expone en Términos y Política de Garantías.
        if obj.slug not in LegalDocument.WHATSAPP_SLUGS:
            return None
        contact = self.context.get("post_sale_contact")
        if contact is None:
            return None
        return PostSaleContactSerializer(contact).data


class AdminLegalDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = LegalDocument
        fields = ["slug", "title", "content", "updated_at"]


class AdminLegalDocumentUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(
        required=False,
        max_length=160,
        trim_whitespace=False,
        error_messages={
            "blank": "El título no puede estar vacío.",
            "max_length": "El título no puede superar 160 caracteres.",
        },
    )
    content = serializers.CharField(
        required=False,
        trim_whitespace=False,
        error_messages={"blank": "El contenido no puede estar vacío."},
    )

    def validate_title(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("El título no puede estar vacío.")
        return cleaned

    def validate_content(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("El contenido no puede estar vacío.")
        return cleaned

    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError(
                "Envía al menos el título o el contenido para actualizar."
            )
        return attrs


class AdminLegalOverviewSerializer(serializers.Serializer):
    documents = AdminLegalDocumentSerializer(many=True)
    post_sale_contact = PostSaleContactSerializer()
