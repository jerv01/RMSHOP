from django.conf import settings
from rest_framework import serializers


class ChatHistoryItemSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "model"])
    text = serializers.CharField(max_length=2000, allow_blank=True, trim_whitespace=True)


class ChatMessageInputSerializer(serializers.Serializer):
    """Mensaje de texto del cliente y el historial reciente que guarda su navegador."""

    message = serializers.CharField(
        max_length=settings.CHATBOT_MAX_MESSAGE_CHARS,
        trim_whitespace=True,
        error_messages={
            "blank": "Escribe un mensaje.",
            "max_length": (
                f"El mensaje no puede superar {settings.CHATBOT_MAX_MESSAGE_CHARS} caracteres."
            ),
        },
    )
    history = serializers.ListField(
        child=ChatHistoryItemSerializer(),
        required=False,
        default=list,
        max_length=settings.CHATBOT_MAX_HISTORY,
    )


class ChatUsageSerializer(serializers.Serializer):
    used = serializers.IntegerField()
    limit = serializers.IntegerField()
    remaining = serializers.IntegerField()
    resets_at = serializers.DateTimeField()


class ChatProductVariantSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    color = serializers.CharField()
    size = serializers.CharField()
    available_stock = serializers.IntegerField()


class ChatProductSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    price = serializers.CharField()
    image_url = serializers.CharField(allow_null=True)
    image_alt = serializers.CharField()
    variants = ChatProductVariantSerializer(many=True)


class ChatCartActionSerializer(serializers.Serializer):
    """Cambio del carrito ya aplicado, con datos reales del catálogo (HU-53, HU-53b, HU-54)."""

    type = serializers.ChoiceField(choices=["add", "update", "remove", "re_reserve"])
    product_name = serializers.CharField()
    color = serializers.CharField()
    size = serializers.CharField()
    quantity = serializers.IntegerField()


class ChatReplySerializer(serializers.Serializer):
    reply = serializers.CharField()
    status = serializers.ChoiceField(choices=["ok", "out_of_scope", "fallback", "sensitive_data"])
    products = ChatProductSerializer(many=True)
    actions = ChatCartActionSerializer(many=True)
    cart_updated = serializers.BooleanField()
    checkout_ready = serializers.BooleanField()
    suggest_catalog = serializers.BooleanField()
    usage = ChatUsageSerializer()
