from __future__ import annotations

import time
from datetime import timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product, ProductVariant
from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def admin_user(db: Any) -> User:
    return User.objects.create(
        clerk_user_id="user_hu40_admin",
        email="admin.hu40@rmshop.co",
        first_name="Camila",
        last_name="Admin",
    )


@pytest.fixture
def customer_user(db: Any) -> User:
    return User.objects.create(
        clerk_user_id="user_hu40_customer",
        email="cliente.hu40@example.com",
        first_name="Mateo",
        last_name="Restrepo",
    )


@pytest.fixture
def other_customer_user(db: Any) -> User:
    return User.objects.create(
        clerk_user_id="user_hu40_other_customer",
        email="otro.hu40@example.com",
        first_name="Valentina",
        last_name="Soto",
    )


@pytest.fixture
def same_design_variants(
    db: Any,
) -> tuple[Product, ProductVariant, ProductVariant, ProductVariant]:
    category = Category.objects.create(
        name="Colección Básica HU40",
        slug="coleccion-basica-hu40",
    )
    product = Product.objects.create(
        category=category,
        name="Camiseta Heavyweight RM",
        slug="camiseta-heavyweight-rm-hu40",
        description="Diseño minimalista en algodón de alto gramaje.",
        price=Decimal("95000.00"),
        material="Algodón 100%",
    )
    variant_black_m = ProductVariant.objects.create(
        product=product,
        color="Negro",
        size="M",
        stock_quantity=15,
    )
    variant_black_l = ProductVariant.objects.create(
        product=product,
        color="Negro",
        size="L",
        stock_quantity=12,
    )
    variant_white_m = ProductVariant.objects.create(
        product=product,
        color="Blanco",
        size="M",
        stock_quantity=20,
    )
    return product, variant_black_m, variant_black_l, variant_white_m


@pytest.fixture
def detailed_order(
    db: Any,
    customer_user: User,
    admin_user: User,
    same_design_variants: tuple[Product, ProductVariant, ProductVariant, ProductVariant],
) -> Order:
    product, variant_black_m, variant_black_l, variant_white_m = same_design_variants
    order = Order.objects.create(
        user=customer_user,
        order_number="RM-20260720-HU40",
        status=OrderStatus.SHIPPED,
        subtotal=Decimal("570000.00"),
        shipping_cost=Decimal("15000.00"),
        total=Decimal("585000.00"),
        municipality="Envigado",
        address_line="Carrera 43A # 25Sur-15 Apto 804",
        recipient_name="Mateo Restrepo",
        phone="3109876543",
        payment_expires_at=timezone.now() + timedelta(minutes=15),
    )
    OrderItem.objects.create(
        order=order,
        variant=variant_black_m,
        product_name=product.name,
        color=variant_black_m.color,
        size=variant_black_m.size,
        unit_price=Decimal("95000.00"),
        quantity=2,
        subtotal=Decimal("190000.00"),
    )
    OrderItem.objects.create(
        order=order,
        variant=variant_black_l,
        product_name=product.name,
        color=variant_black_l.color,
        size=variant_black_l.size,
        unit_price=Decimal("95000.00"),
        quantity=1,
        subtotal=Decimal("95000.00"),
    )
    OrderItem.objects.create(
        order=order,
        variant=variant_white_m,
        product_name=product.name,
        color=variant_white_m.color,
        size=variant_white_m.size,
        unit_price=Decimal("95000.00"),
        quantity=3,
        subtotal=Decimal("285000.00"),
    )

    OrderStatusHistory.objects.create(
        order=order,
        from_status="",
        to_status=OrderStatus.PENDING_PAYMENT,
        changed_by=customer_user,
        note="Pedido registrado por el cliente",
    )
    OrderStatusHistory.objects.create(
        order=order,
        from_status=OrderStatus.PENDING_PAYMENT,
        to_status=OrderStatus.PAYMENT_APPROVED,
        changed_by=None,
        note="Webhook Wompi: transacción aprobada",
    )
    OrderStatusHistory.objects.create(
        order=order,
        from_status=OrderStatus.PAYMENT_APPROVED,
        to_status=OrderStatus.IN_PREPARATION,
        changed_by=admin_user,
        note="Alistamiento iniciado en bodega",
    )
    OrderStatusHistory.objects.create(
        order=order,
        from_status=OrderStatus.IN_PREPARATION,
        to_status=OrderStatus.SHIPPED,
        changed_by=None,
        note="Despacho registrado en transportadora",
    )
    return order


def _authenticate_as_admin(api_client: APIClient, admin_user: User) -> None:
    api_client.force_authenticate(
        user=admin_user,
        token=ClerkClaims(
            sub=admin_user.clerk_user_id,
            email=admin_user.email,
            role="admin",
        ),
    )


@pytest.mark.django_db
class TestHU40AdminOrderDetailAcceptance:
    """Pruebas de aceptación para HU-40: Ver detalle de pedido (Admin)."""

    def test_ac_hu40_1_admin_views_complete_order_detail_and_status_history(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
        detailed_order: Order,
    ) -> None:
        _authenticate_as_admin(api_client, admin_user)

        response = api_client.get(f"/api/v1/admin/orders/{detailed_order.order_number}/")

        assert response.status_code == status.HTTP_200_OK
        assert "no-store" in response["Cache-Control"]

        expected_keys = {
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
        }
        assert set(response.data.keys()) == expected_keys

        assert response.data["order_number"] == "RM-20260720-HU40"
        assert response.data["status"] == OrderStatus.SHIPPED
        assert response.data["status_label"] == OrderStatus.SHIPPED.label
        assert response.data["municipality"] == "Envigado"
        assert response.data["address_line"] == "Carrera 43A # 25Sur-15 Apto 804"
        assert response.data["recipient_name"] == "Mateo Restrepo"
        assert response.data["phone"] == "3109876543"
        assert Decimal(response.data["subtotal"]) == Decimal("570000.00")
        assert Decimal(response.data["shipping_cost"]) == Decimal("15000.00")
        assert Decimal(response.data["total"]) == Decimal("585000.00")

        assert response.data["customer"] == {
            "id": customer_user.id,
            "email": "cliente.hu40@example.com",
            "first_name": "Mateo",
            "last_name": "Restrepo",
            "full_name": "Mateo Restrepo",
        }

        history = response.data["status_history"]
        assert len(history) == 4
        assert [entry["to_status"] for entry in history] == [
            OrderStatus.PENDING_PAYMENT,
            OrderStatus.PAYMENT_APPROVED,
            OrderStatus.IN_PREPARATION,
            OrderStatus.SHIPPED,
        ]
        assert history[0]["from_status"] == ""
        assert history[0]["from_status_label"] == ""
        assert history[0]["to_status_label"] == OrderStatus.PENDING_PAYMENT.label
        assert history[0]["is_automatic"] is False

        assert history[1]["from_status"] == OrderStatus.PENDING_PAYMENT
        assert history[1]["from_status_label"] == OrderStatus.PENDING_PAYMENT.label
        assert history[1]["to_status"] == OrderStatus.PAYMENT_APPROVED
        assert history[1]["to_status_label"] == OrderStatus.PAYMENT_APPROVED.label
        assert history[1]["is_automatic"] is True
        assert history[1]["note"] == "Webhook Wompi: transacción aprobada"

        assert history[2]["is_automatic"] is False
        assert history[2]["note"] == "Alistamiento iniciado en bodega"
        assert history[3]["is_automatic"] is True
        assert history[3]["note"] == "Despacho registrado en transportadora"

    def test_ac_hu40_1_endpoint_works_without_trailing_slash(
        self,
        api_client: APIClient,
        admin_user: User,
        detailed_order: Order,
    ) -> None:
        _authenticate_as_admin(api_client, admin_user)

        response = api_client.get(f"/api/v1/admin/orders/{detailed_order.order_number}")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["order_number"] == detailed_order.order_number

    def test_ac_hu40_1_customer_full_name_falls_back_to_email_when_names_are_blank(
        self,
        api_client: APIClient,
        admin_user: User,
    ) -> None:
        nameless_customer = User.objects.create(
            clerk_user_id="user_hu40_nameless",
            email="sin.nombre@example.com",
            first_name="",
            last_name="",
        )
        order = Order.objects.create(
            user=nameless_customer,
            order_number="RM-20260720-NAMELESS",
            status=OrderStatus.PENDING_PAYMENT,
            subtotal=Decimal("50000.00"),
            shipping_cost=Decimal("10000.00"),
            total=Decimal("60000.00"),
            municipality="Bogotá",
            address_line="Calle 72 # 10-07",
            recipient_name="Cliente RM",
            phone="3000000000",
            payment_expires_at=timezone.now() + timedelta(minutes=15),
        )
        _authenticate_as_admin(api_client, admin_user)

        response = api_client.get(f"/api/v1/admin/orders/{order.order_number}/")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["customer"]["full_name"] == "sin.nombre@example.com"

    def test_ac_hu40_2_nonexistent_order_returns_404_with_clear_message(
        self,
        api_client: APIClient,
        admin_user: User,
    ) -> None:
        _authenticate_as_admin(api_client, admin_user)

        response = api_client.get("/api/v1/admin/orders/RM-99999999-NOEXISTE/")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.data == {
            "code": "not_found",
            "message": "Pedido no encontrado",
            "fields": {},
        }

    def test_ac_hu40_3_multiple_variants_of_same_design_are_listed_separately(
        self,
        api_client: APIClient,
        admin_user: User,
        detailed_order: Order,
        same_design_variants: tuple[Product, ProductVariant, ProductVariant, ProductVariant],
    ) -> None:
        product, variant_black_m, variant_black_l, variant_white_m = same_design_variants
        _authenticate_as_admin(api_client, admin_user)

        response = api_client.get(f"/api/v1/admin/orders/{detailed_order.order_number}/")

        assert response.status_code == status.HTTP_200_OK
        items = response.data["items"]
        assert len(items) == 3

        assert items[0]["variant_id"] == variant_black_m.id
        assert items[0]["product_name"] == product.name
        assert items[0]["color"] == "Negro"
        assert items[0]["size"] == "M"
        assert items[0]["quantity"] == 2
        assert Decimal(items[0]["unit_price"]) == Decimal("95000.00")
        assert Decimal(items[0]["subtotal"]) == Decimal("190000.00")

        assert items[1]["variant_id"] == variant_black_l.id
        assert items[1]["product_name"] == product.name
        assert items[1]["color"] == "Negro"
        assert items[1]["size"] == "L"
        assert items[1]["quantity"] == 1
        assert Decimal(items[1]["unit_price"]) == Decimal("95000.00")
        assert Decimal(items[1]["subtotal"]) == Decimal("95000.00")

        assert items[2]["variant_id"] == variant_white_m.id
        assert items[2]["product_name"] == product.name
        assert items[2]["color"] == "Blanco"
        assert items[2]["size"] == "M"
        assert items[2]["quantity"] == 3
        assert Decimal(items[2]["unit_price"]) == Decimal("95000.00")
        assert Decimal(items[2]["subtotal"]) == Decimal("285000.00")


@pytest.mark.django_db
class TestHU40AdminOrderDetailSecurity:
    """Pruebas de autorización y protección de datos personales en el endpoint admin."""

    def test_unauthenticated_request_returns_401(
        self,
        api_client: APIClient,
        detailed_order: Order,
    ) -> None:
        response = api_client.get(f"/api/v1/admin/orders/{detailed_order.order_number}/")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.data["code"] == "not_authenticated"

    def test_invalid_token_returns_401(
        self,
        api_client: APIClient,
        detailed_order: Order,
    ) -> None:
        with patch(
            "apps.users.authentication.verify_session_token",
            side_effect=TokenVerificationFailed("Invalid token"),
        ):
            response = api_client.get(
                f"/api/v1/admin/orders/{detailed_order.order_number}/",
                HTTP_AUTHORIZATION="Bearer invalid-token",
            )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.data["code"] == "authentication_failed"

    def test_customer_without_admin_role_cannot_access_admin_order_detail(
        self,
        api_client: APIClient,
        customer_user: User,
        other_customer_user: User,
        detailed_order: Order,
    ) -> None:
        for user, role in ((customer_user, None), (other_customer_user, "customer")):
            api_client.force_authenticate(
                user=user,
                token=ClerkClaims(
                    sub=user.clerk_user_id,
                    email=user.email,
                    role=role,
                ),
            )
            response = api_client.get(f"/api/v1/admin/orders/{detailed_order.order_number}/")

            assert response.status_code == status.HTTP_403_FORBIDDEN
            assert response.data["code"] == "permission_denied"
            assert "customer" not in response.data
            assert "address_line" not in response.data


@pytest.mark.django_db
class TestHU40AdminOrderDetailPerformance:
    """Verificación de ausencia de N+1 y tiempo de respuesta menor a 3 segundos."""

    def test_admin_order_detail_avoids_n_plus_1_and_responds_under_3_seconds(
        self,
        api_client: APIClient,
        admin_user: User,
        detailed_order: Order,
        django_assert_num_queries: Any,
    ) -> None:
        _authenticate_as_admin(api_client, admin_user)

        start = time.perf_counter()
        with django_assert_num_queries(3):
            response = api_client.get(f"/api/v1/admin/orders/{detailed_order.order_number}/")
        elapsed = time.perf_counter() - start

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["items"]) == 3
        assert len(response.data["status_history"]) == 4
        assert elapsed < 3.0
