from collections.abc import Mapping

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.exceptions import ApiError
from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from apps.orders.services import MANUAL_ADMIN_STATUSES
from apps.shipping.services import get_zone_for_municipality
from apps.users.models import User


class CheckoutInputSerializer(serializers.Serializer):
    """Datos de envío validados antes de crear el pedido (HU-25)."""

    municipality = serializers.CharField(
        max_length=100,
        error_messages={
            "required": "Selecciona un municipio de entrega.",
            "blank": "Selecciona un municipio de entrega.",
            "max_length": "El nombre del municipio es demasiado largo.",
        },
    )
    address_line = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        error_messages={
            "required": "Ingresa la dirección de entrega.",
            "blank": "Ingresa la dirección de entrega.",
            "max_length": "La dirección no puede superar 255 caracteres.",
        },
    )
    recipient_name = serializers.CharField(
        max_length=120,
        error_messages={
            "required": "Ingresa el nombre de quien recibe el pedido.",
            "blank": "Ingresa el nombre de quien recibe el pedido.",
            "max_length": "El nombre de quien recibe no puede superar 120 caracteres.",
        },
    )
    phone = serializers.RegexField(
        regex=r"^\+?[0-9 ]{7,20}$",
        max_length=20,
        error_messages={
            "required": "Ingresa un teléfono de contacto.",
            "blank": "Ingresa un teléfono de contacto.",
            "max_length": "El teléfono no puede superar 20 caracteres.",
            "invalid": "Ingresa un teléfono válido (solo números).",
        },
    )

    def validate_address_line(self, value: str) -> str:
        """Conserva caracteres válidos de nomenclatura y evita direcciones solo vacías."""
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Ingresa la dirección de entrega.")
        return value

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)

        errors: dict[str, list] = {}
        ret = None
        try:
            ret = super().to_internal_value(data)
        except serializers.ValidationError as exc:
            if isinstance(exc.detail, dict):
                errors = {
                    key: list(value) if isinstance(value, list) else [value]
                    for key, value in exc.detail.items()
                }
            else:
                raise

        if "municipality" not in errors:
            raw_municipality = str(data.get("municipality") or "").strip()
            if raw_municipality:
                try:
                    get_zone_for_municipality(municipality=raw_municipality)
                except ApiError as exc:
                    # Conserva municipality_not_covered si es el único fallo;
                    # si hay más campos inválidos, se reportan todos juntos (AC-HU-63-2).
                    if not errors:
                        raise
                    errors["municipality"] = [str(exc.detail)]

        if errors:
            raise serializers.ValidationError(errors)
        return ret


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


class AdminOrderStatusHistorySerializer(OrderStatusHistorySerializer):
    """Entrada del historial con origen legible para el panel de administración (HU-42)."""

    origin = serializers.SerializerMethodField()

    class Meta(OrderStatusHistorySerializer.Meta):
        fields = [*OrderStatusHistorySerializer.Meta.fields, "origin"]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_origin(self, obj: OrderStatusHistory) -> str:
        if obj.changed_by_id is None:
            return "Sistema"
        if obj.to_status in MANUAL_ADMIN_STATUSES:
            return "Administrador"
        if obj.changed_by_id == obj.order.user_id:
            return "Cliente"
        return "Administrador"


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


class AdminOrderCustomerSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "full_name"]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_full_name(self, obj: User) -> str:
        return f"{obj.first_name} {obj.last_name}".strip() or obj.email


class AdminOrderListSerializer(serializers.ModelSerializer):
    customer = AdminOrderCustomerSerializer(source="user", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Order
        fields = ["order_number", "customer", "created_at", "total", "status", "status_label"]
        read_only_fields = fields


class AdminOrderListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = AdminOrderListSerializer(many=True)
    message = serializers.CharField(allow_null=True)


class AdminOrderDetailSerializer(serializers.ModelSerializer):
    """Detalle completo de un pedido para el panel de administración (HU-40)."""

    customer = AdminOrderCustomerSerializer(source="user", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)
    status_history = AdminOrderStatusHistorySerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "order_number",
            "status",
            "status_label",
            "customer",
            "municipality",
            "address_line",
            "recipient_name",
            "phone",
            "subtotal",
            "shipping_cost",
            "total",
            "payment_expires_at",
            "created_at",
            "updated_at",
            "items",
            "status_history",
        ]
        read_only_fields = fields


class AdminOrderStatusUpdateInputSerializer(serializers.Serializer):
    """Datos de entrada para actualizar manualmente el estado de un pedido (HU-41)."""

    status = serializers.ChoiceField(
        choices=[(s.value, s.label) for s in MANUAL_ADMIN_STATUSES],
        error_messages={
            "invalid_choice": (
                "Solo se permiten los estados manuales: En preparación, Enviado o Entregado."
            ),
            "required": "Debes indicar el nuevo estado del pedido.",
        },
    )
    note = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")
