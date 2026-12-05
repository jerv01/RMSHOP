from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import exceptions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.orders.models import Order
from apps.orders.selectors import (
    get_admin_order_by_number,
    get_customer_orders_with_details,
    list_admin_orders,
    list_customer_orders,
    list_order_status_history,
)
from apps.orders.serializers import (
    AdminOrderDetailSerializer,
    AdminOrderListResponseSerializer,
    AdminOrderListSerializer,
    AdminOrderStatusUpdateInputSerializer,
    CheckoutInputSerializer,
    OrderCancelInputSerializer,
    OrderListSerializer,
    OrderSerializer,
    OrderStatusHistorySerializer,
)
from apps.orders.services import (
    cancel_customer_order,
    create_order_from_cart,
    update_admin_order_status,
)
from apps.users.permissions import IsCustomer, IsRMAdmin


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


class AdminOrderPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.page.paginator.count,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
                "message": "No hay pedidos" if self.page.paginator.count == 0 else None,
            },
            headers={"Cache-Control": "no-store"},
        )


class AdminOrderListView(APIView):
    """Lista paginada de todos los pedidos para el administrador (HU-39)."""

    permission_classes = [IsRMAdmin]

    @extend_schema(
        summary="Listar todos los pedidos (Admin)",
        description=(
            "Lista paginada de todos los pedidos con datos del cliente, fecha, total "
            "y estado actual, filtrable por estado."
        ),
        parameters=[
            OpenApiParameter(
                name="status",
                type=str,
                required=False,
                description="Filtrar por estado de pedido",
            )
        ],
        responses={200: AdminOrderListResponseSerializer},
        tags=["Administración - Pedidos"],
    )
    def get(self, request):
        queryset = list_admin_orders(status_filter=request.query_params.get("status"))
        paginator = AdminOrderPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = AdminOrderListSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class OrderNotFound(ApiError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "not_found"
    default_detail = "Pedido no encontrado"


class AdminOrderDetailView(APIView):
    """Detalle completo de un pedido para el administrador (HU-40)."""

    permission_classes = [IsRMAdmin]

    @extend_schema(
        summary="Detalle de pedido (Admin)",
        responses={200: AdminOrderDetailSerializer},
        tags=["Admin - Orders"],
    )
    def get(self, request, order_number: str):
        try:
            order = get_admin_order_by_number(order_number=order_number)
        except Order.DoesNotExist:
            raise OrderNotFound() from None
        serializer = AdminOrderDetailSerializer(order)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
            headers={"Cache-Control": "no-store"},
        )


class AdminOrderStatusUpdateView(APIView):
    """Actualiza manualmente el estado de un pedido desde administración (HU-41)."""

    permission_classes = [IsRMAdmin]

    @extend_schema(
        summary="Actualizar estado de pedido (Admin)",
        request=AdminOrderStatusUpdateInputSerializer,
        responses={200: AdminOrderDetailSerializer, 400: None, 404: None},
        tags=["Admin - Orders"],
    )
    def patch(self, request, order_number: str):
        serializer = AdminOrderStatusUpdateInputSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            update_admin_order_status(
                order_number=order_number,
                admin_user=request.user,
                to_status=serializer.validated_data["status"],
                note=serializer.validated_data["note"],
            )
        except Order.DoesNotExist:
            raise OrderNotFound() from None
        order = get_admin_order_by_number(order_number=order_number)
        return Response(
            AdminOrderDetailSerializer(order).data,
            status=status.HTTP_200_OK,
            headers={"Cache-Control": "no-store"},
        )
