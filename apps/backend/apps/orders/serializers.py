from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory


class CheckoutInputSerializer(serializers.Serializer):
    """Datos de envío validados antes de crear el pedido (HU-25)."""

    municipality = serializers.CharField(
        max_length=100,
        error_messages={"blank": "Selecciona un municipio de entrega."},
    )
    address_line = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        error_messages={
            "blank": "Ingresa la dirección de entrega.",
            "max_length": "La dirección no puede superar 255 caracteres.",
        },
    )
    recipient_name = serializers.CharField(max_length=120)
    phone = serializers.RegexField(
        regex=r"^\+?[0-9 ]{7,20}$",
        max_length=20,
        error_messages={"invalid": "Ingresa un teléfono válido (solo números)."},
    )

    def validate_address_line(self, value: str) -> str:
        """Conserva caracteres válidos de nomenclatura y evita direcciones solo vacías."""
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Ingresa la dirección de entrega.")
        return value


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            "id",
            "variant_id",
            "product_name",
            "color",
            "size",
            "unit_price",
            "quantity",
            "subtotal",
        ]


class OrderStatusHistorySerializer(serializers.ModelSerializer):
    from_status_label = serializers.SerializerMethodField()
    to_status_label = serializers.CharField(source="get_to_status_display", read_only=True)
    is_automatic = serializers.SerializerMethodField()

    class Meta:
        model = OrderStatusHistory
        fields = [
            "id",
            "from_status",
            "from_status_label",
            "to_status",
            "to_status_label",
            "is_automatic",
            "note",
            "created_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_from_status_label(self, obj: OrderStatusHistory) -> str:
        return OrderStatus(obj.from_status).label if obj.from_status else ""

    @extend_schema_field(serializers.BooleanField())
    def get_is_automatic(self, obj: OrderStatusHistory) -> bool:
        return obj.changed_by_id is None


class OrderSerializer(serializers.ModelSerializer):
    """Detalle del pedido. `status_label` muestra el estado en texto, no solo con color (HU-21)."""

    status_label = serializers.CharField(source="get_status_display", read_only=True)
    can_cancel = serializers.SerializerMethodField()
    items = OrderItemSerializer(many=True, read_only=True)
    status_history = OrderStatusHistorySerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "order_number",
            "status",
            "status_label",
            "can_cancel",
            "subtotal",
            "shipping_cost",
            "total",
            "municipality",
            "address_line",
            "recipient_name",
            "phone",
            "payment_expires_at",
            "created_at",
            "updated_at",
            "items",
            "status_history",
        ]

    @extend_schema_field(serializers.BooleanField())
    def get_can_cancel(self, obj: Order) -> bool:
        return obj.status == OrderStatus.PENDING_PAYMENT


class OrderCancelInputSerializer(serializers.Serializer):
    """Datos opcionales de confirmación para cancelar un pedido antes del pago (HU-32)."""

    confirmed = serializers.BooleanField(required=False, default=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")

    def validate_confirmed(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError("Debes confirmar la cancelación del pedido.")
        return value


class OrderListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Order
        fields = ["order_number", "status", "status_label", "total", "created_at"]
