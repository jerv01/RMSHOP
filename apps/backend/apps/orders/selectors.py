from django.db.models import Prefetch, QuerySet

from apps.orders.models import Order, OrderItem, OrderStatusHistory
from apps.users.models import User


def list_customer_orders(*, user: User) -> QuerySet[Order]:
    """Retorna los pedidos del cliente ordenados del más reciente al más antiguo (HU-29)."""
    return Order.objects.filter(user=user).order_by("-created_at", "-id")


def get_customer_orders_with_details(*, user: User) -> QuerySet[Order]:
    """Pedidos del cliente con ítems e historial precargados; nunca expone pedidos ajenos."""
    return (
        Order.objects.filter(user=user)
        .prefetch_related(
            Prefetch("items", queryset=OrderItem.objects.order_by("id")),
            Prefetch(
                "status_history",
                queryset=OrderStatusHistory.objects.order_by("created_at", "id"),
            ),
        )
        .order_by("-created_at", "-id")
    )


def get_customer_order_by_number(*, user: User, order_number: str) -> Order:
    """Retorna el pedido del cliente con ítems e historial o lanza Order.DoesNotExist (HU-30)."""
    return get_customer_orders_with_details(user=user).get(order_number=order_number)


def list_order_status_history(*, user: User, order_number: str) -> QuerySet[OrderStatusHistory]:
    """Retorna en orden cronológico los cambios de estado del pedido del cliente (HU-31)."""
    order = Order.objects.only("id").get(user=user, order_number=order_number)
    return OrderStatusHistory.objects.filter(order=order).order_by("created_at", "id")
