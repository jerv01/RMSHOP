from django.core.exceptions import ValidationError
from django.db.models import Prefetch, QuerySet

from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from apps.users.models import User


def list_customer_orders(*, user: User) -> QuerySet[Order]:
    """Retorna los pedidos del cliente ordenados del más reciente al más antiguo (HU-29)."""
    return Order.objects.filter(user=user).order_by("-created_at", "-id")


def _order_detail_prefetches() -> tuple[Prefetch, Prefetch]:
    return (
        Prefetch("items", queryset=OrderItem.objects.order_by("id")),
        Prefetch(
            "status_history",
            queryset=OrderStatusHistory.objects.select_related("order").order_by(
                "created_at", "id"
            ),
        ),
    )


def get_customer_orders_with_details(*, user: User) -> QuerySet[Order]:
    """Pedidos del cliente con ítems e historial precargados; nunca expone pedidos ajenos."""
    return (
        Order.objects.filter(user=user)
        .prefetch_related(*_order_detail_prefetches())
        .order_by("-created_at", "-id")
    )


def get_customer_order_by_number(*, user: User, order_number: str) -> Order:
    """Retorna el pedido del cliente con ítems e historial o lanza Order.DoesNotExist (HU-30)."""
    return get_customer_orders_with_details(user=user).get(order_number=order_number)


def list_order_status_history(*, user: User, order_number: str) -> QuerySet[OrderStatusHistory]:
    """Retorna en orden cronológico los cambios de estado del pedido del cliente (HU-31)."""
    order = Order.objects.only("id").get(user=user, order_number=order_number)
    return OrderStatusHistory.objects.filter(order=order).order_by("created_at", "id")


def list_admin_orders(*, status_filter: str | None = None) -> QuerySet[Order]:
    """Lista todos los pedidos con datos del cliente para el panel de administración (HU-39)."""
    qs = Order.objects.select_related("user").order_by("-created_at", "-id")
    normalized = (status_filter or "").strip()
    if normalized:
        if normalized not in OrderStatus.values:
            raise ValidationError({"status": ["Estado de pedido no válido."]})
        qs = qs.filter(status=normalized)
    return qs


def get_admin_order_by_number(*, order_number: str) -> Order:
    """Retorna el pedido por número con cliente, ítems e historial para Admin (HU-40)."""
    return (
        Order.objects.select_related("user")
        .prefetch_related(*_order_detail_prefetches())
        .get(order_number=order_number)
    )
