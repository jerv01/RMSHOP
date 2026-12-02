from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.orders.models import Order
from apps.orders.selectors import (
    get_customer_orders_with_details,
    list_customer_orders,
    list_order_status_history,
)
from apps.orders.serializers import (
    CheckoutInputSerializer,
    OrderCancelInputSerializer,
    OrderListSerializer,
    OrderSerializer,
    OrderStatusHistorySerializer,
)
from apps.orders.services import cancel_customer_order, create_order_from_cart
from apps.users.permissions import IsCustomer


def customer_orders(user):
    """Pedidos del cliente con sus ítems e historial; nunca expone pedidos de otros usuarios."""
    return get_customer_orders_with_details(user=user)


def get_customer_order(user, order_number: str) -> Order:
    return get_object_or_404(customer_orders(user), order_number=order_number)


class CheckoutView(APIView):
    """Crea el pedido «Pendiente de Pago» desde el carrito (HU-21, checkout provisional)."""

    permission_classes = [IsCustomer]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout"

    @extend_schema(
        request=CheckoutInputSerializer,
        responses={201: OrderSerializer},
        summary="Crear pedido desde el carrito",
        tags=["Pedidos"],
    )
    def post(self, request):
        serializer = CheckoutInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = create_order_from_cart(user=request.user, **serializer.validated_data)
        order = get_customer_order(request.user, order.order_number)
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


class OrderListView(APIView):
    """Lista los pedidos del cliente, del más reciente al más antiguo (HU-21, HU-29)."""

    permission_classes = [IsCustomer]

    @extend_schema(
        responses={200: OrderListSerializer(many=True)},
        summary="Mis pedidos",
        tags=["Pedidos"],
    )
    def get(self, request):
        orders = list_customer_orders(user=request.user)
        return Response(
            OrderListSerializer(orders, many=True).data,
            headers={"Cache-Control": "no-store"},
        )


class OrderDetailView(APIView):
    """Detalle de un pedido del cliente con su estado en texto (AC-HU-21-1, HU-30)."""

    permission_classes = [IsCustomer]

    @extend_schema(
        responses={200: OrderSerializer},
        summary="Detalle de mi pedido",
        tags=["Pedidos"],
    )
    def get(self, request, order_number: str):
        order = get_customer_order(request.user, order_number)
        return Response(
            OrderSerializer(order).data,
            headers={"Cache-Control": "no-store"},
        )


class OrderHistoryView(APIView):
    """Historial completo de cambios de estado de un pedido del cliente (HU-31)."""

    permission_classes = [IsCustomer]

    @extend_schema(
        summary="Consultar historial de estados del pedido",
        description=(
            "Retorna en orden cronológico e inalterable todos los cambios de estado "
            "del pedido del cliente autenticado."
        ),
        responses={200: OrderStatusHistorySerializer(many=True), 404: None},
        tags=["Pedidos"],
    )
    def get(self, request, order_number: str):
        try:
            history = list_order_status_history(user=request.user, order_number=order_number)
        except Order.DoesNotExist:
            raise exceptions.NotFound("El pedido solicitado no existe.") from None
        return Response(
            OrderStatusHistorySerializer(history, many=True).data,
            headers={"Cache-Control": "no-store"},
        )


class OrderCancelView(APIView):
    """Permite al cliente cancelar un pedido en estado Pendiente de Pago (HU-32)."""

    permission_classes = [IsCustomer]

    @extend_schema(
        summary="Cancelar pedido antes del pago",
        description=(
            "Permite al cliente cancelar un pedido en estado Pendiente de Pago, "
            "liberando el stock retenido y registrando la cancelación."
        ),
        request=OrderCancelInputSerializer,
        responses={200: OrderSerializer, 400: None, 404: None, 409: None},
        tags=["Pedidos"],
    )
    def post(self, request, order_number: str):
        serializer = OrderCancelInputSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            cancel_customer_order(
                user=request.user,
                order_number=order_number,
                note=serializer.validated_data["note"],
            )
        except Order.DoesNotExist:
            raise exceptions.NotFound("El pedido solicitado no existe.") from None
        order = get_customer_order(request.user, order_number)
        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_200_OK,
            headers={"Cache-Control": "no-store"},
        )
