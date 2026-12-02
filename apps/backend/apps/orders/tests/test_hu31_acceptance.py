from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.cart.services import add_to_cart
from apps.catalog.models import Category, Product, ProductStatus, ProductVariant
from apps.orders.models import Order, OrderStatus, OrderStatusHistory
from apps.orders.serializers import OrderStatusHistorySerializer
from apps.orders.services import change_order_status, create_order_from_cart
from apps.shipping.models import ShippingZone
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User


def _auth_client(user: User, role: str | None = None) -> APIClient:
    client = APIClient()
    claims = ClerkClaims(
        sub=user.clerk_user_id,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        role=role,
    )
    client.force_authenticate(user=user, token=claims)
    return client


@pytest.fixture
def customer(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu31_customer",
        email="customer_hu31@example.com",
        first_name="Valeria",
        last_name="Gómez",
    )


@pytest.fixture
def other_customer(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu31_other",
        email="other_hu31@example.com",
        first_name="Carlos",
        last_name="Pérez",
    )


@pytest.fixture
def admin_user(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu31_admin",
        email="admin_hu31@example.com",
        first_name="Admin",
        last_name="RMShop",
    )


@pytest.fixture
def catalog_variant(db) -> ProductVariant:
    ShippingZone.objects.get_or_create(
        municipality="Cali",
        defaults={"fee": Decimal("5000"), "is_active": True},
    )
    category, _ = Category.objects.get_or_create(
        slug="camisetas-hu31",
        defaults={"name": "Camisetas HU31"},
    )
    product = Product.objects.create(
        name="Camiseta Oversize HU31",
        slug="camiseta-oversize-hu31",
        description="Camiseta para pruebas de aceptación HU-31",
        price=Decimal("65000"),
        material="100% Algodón",
        category=category,
        status=ProductStatus.PUBLISHED,
    )
    return ProductVariant.objects.create(
        product=product,
        size="M",
        color="Negro",
        stock_quantity=25,
    )


def _create_order_via_checkout(user: User, variant: ProductVariant) -> Order:
    add_to_cart(user=user, variant_id=variant.id, quantity=1)
    return create_order_from_cart(
        user=user,
        municipality="Cali",
        address_line="Carrera 100 # 15-20 Apto 401",
        recipient_name="Valeria Gómez",
        phone="3151234567",
    )


@pytest.mark.django_db
class TestHU31AC1HappyPathThreeChanges:
    """AC-HU-31-1 (Camino feliz):
    Dado un pedido con 3 cambios de estado posteriores, cuando el cliente abre
    el historial, entonces ve los cambios registrados (tanto manuales como
    automáticos) en orden cronológico con fecha y hora.
    """

    def test_customer_sees_initial_and_three_subsequent_changes_with_timestamps(
        self,
        customer: User,
        admin_user: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)

        # Cambio 1 (Automático - sistema/pasarela)
        change_order_status(
            order=order,
            to_status=OrderStatus.PAYMENT_APPROVED,
            changed_by=None,
            note="Pago aprobado automáticamente por pasarela.",
        )
        # Cambio 2 (Manual - administrador)
        change_order_status(
            order=order,
            to_status=OrderStatus.IN_PREPARATION,
            changed_by=admin_user,
            note="Pedido en alistamiento en bodega principal.",
        )
        # Cambio 3 (Manual - administrador)
        change_order_status(
            order=order,
            to_status=OrderStatus.SHIPPED,
            changed_by=admin_user,
            note="Entregado a transportadora guía #RM-9988.",
        )

        client = _auth_client(customer)
        history_response = client.get(f"/api/v1/orders/{order.order_number}/history")

        assert history_response.status_code == 200
        assert history_response["Cache-Control"] == "no-store"

        history_data = history_response.json()
        assert len(history_data) == 4

        expected_sequence = [
            {
                "from_status": "",
                "from_status_label": "",
                "to_status": "pending_payment",
                "to_status_label": "Pendiente de Pago",
                "is_automatic": False,
                "note": "Pedido creado al iniciar el pago.",
            },
            {
                "from_status": "pending_payment",
                "from_status_label": "Pendiente de Pago",
                "to_status": "payment_approved",
                "to_status_label": "Pago aprobado",
                "is_automatic": True,
                "note": "Pago aprobado automáticamente por pasarela.",
            },
            {
                "from_status": "payment_approved",
                "from_status_label": "Pago aprobado",
                "to_status": "in_preparation",
                "to_status_label": "En preparación",
                "is_automatic": False,
                "note": "Pedido en alistamiento en bodega principal.",
            },
            {
                "from_status": "in_preparation",
                "from_status_label": "En preparación",
                "to_status": "shipped",
                "to_status_label": "Enviado",
                "is_automatic": False,
                "note": "Entregado a transportadora guía #RM-9988.",
            },
        ]

        parsed_timestamps = []
        for entry, expected in zip(history_data, expected_sequence, strict=True):
            assert set(entry.keys()) == {
                "id",
                "from_status",
                "from_status_label",
                "to_status",
                "to_status_label",
                "is_automatic",
                "note",
                "created_at",
            }
            for key, value in expected.items():
                assert entry[key] == value
            assert isinstance(entry["created_at"], str) and entry["created_at"]
            parsed_timestamps.append(datetime.fromisoformat(entry["created_at"]))

        assert parsed_timestamps == sorted(parsed_timestamps)

        # Consistencia con el endpoint de detalle del pedido
        detail_response = client.get(f"/api/v1/orders/{order.order_number}")
        assert detail_response.status_code == 200
        assert detail_response.json()["status_history"] == history_data

    def test_history_endpoint_works_with_trailing_slash(
        self,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = _auth_client(customer)

        response = client.get(f"/api/v1/orders/{order.order_number}/history/")

        assert response.status_code == 200
        assert len(response.json()) == 1


@pytest.mark.django_db
class TestHU31AC2NewlyCreatedOrderInitialState:
    """AC-HU-31-2 (Alternativo/Error):
    Dado un pedido recién creado, cuando se abre el historial, entonces muestra
    al menos su estado inicial con su fecha y hora de creación.
    """

    def test_newly_created_order_shows_initial_pending_payment_state(
        self,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = _auth_client(customer)

        response = client.get(f"/api/v1/orders/{order.order_number}/history")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1

        initial = data[0]
        assert initial["from_status"] == ""
        assert initial["from_status_label"] == ""
        assert initial["to_status"] == OrderStatus.PENDING_PAYMENT
        assert initial["to_status_label"] == "Pendiente de Pago"
        assert initial["is_automatic"] is False
        assert initial["note"] == "Pedido creado al iniciar el pago."
        assert datetime.fromisoformat(initial["created_at"]) is not None


@pytest.mark.django_db
class TestHU31AC3SimultaneousChangesCoherentOrdering:
    """AC-HU-31-3 (Caso límite):
    Dados dos cambios casi simultáneos, cuando se muestran, entonces conservan
    un orden coherente.
    """

    def test_simultaneous_rejection_and_cancellation_keep_causal_order(
        self,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)

        change_order_status(
            order=order,
            to_status=OrderStatus.PAYMENT_REJECTED,
            changed_by=None,
            note="Transacción rechazada por el banco.",
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.CANCELLED,
            changed_by=None,
            note="Cancelado inmediatamente tras rechazo de pago.",
        )

        # Forzamos exactamente el mismo timestamp en los cambios casi simultáneos
        simultaneous_ts = timezone.now()
        OrderStatusHistory.objects.filter(order=order).update(created_at=simultaneous_ts)

        client = _auth_client(customer)
        history_res = client.get(f"/api/v1/orders/{order.order_number}/history")
        detail_res = client.get(f"/api/v1/orders/{order.order_number}")

        assert history_res.status_code == 200
        assert detail_res.status_code == 200

        history_data = history_res.json()
        assert detail_res.json()["status_history"] == history_data
        assert [item["to_status"] for item in history_data] == [
            OrderStatus.PENDING_PAYMENT,
            OrderStatus.PAYMENT_REJECTED,
            OrderStatus.CANCELLED,
        ]
        # Cada transición conecta coherentemente con el estado anterior
        for prev_entry, next_entry in zip(history_data, history_data[1:], strict=False):
            assert next_entry["from_status"] == prev_entry["to_status"]
            assert prev_entry["id"] < next_entry["id"]


@pytest.mark.django_db
class TestHU31RNFImmutabilityByCustomer:
    """RNF: El historial es inalterable por el cliente.
    Ningún método HTTP de escritura puede alterar, crear ni borrar registros.
    """

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    def test_customer_cannot_mutate_history_endpoint(
        self,
        method: str,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        before_snapshot = list(
            OrderStatusHistory.objects.filter(order=order).values(
                "id",
                "from_status",
                "to_status",
                "changed_by_id",
                "note",
                "created_at",
            )
        )

        client = _auth_client(customer)
        url = f"/api/v1/orders/{order.order_number}/history"
        payload = {
            "from_status": "pending_payment",
            "to_status": "payment_approved",
            "note": "Intento de manipulación por cliente",
        }

        http_call = getattr(client, method)
        response = http_call(url, data=payload, format="json")

        assert response.status_code == 405
        assert response.json()["code"] == "method_not_allowed"

        after_snapshot = list(
            OrderStatusHistory.objects.filter(order=order).values(
                "id",
                "from_status",
                "to_status",
                "changed_by_id",
                "note",
                "created_at",
            )
        )
        assert after_snapshot == before_snapshot

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    def test_customer_cannot_mutate_order_detail_status_history(
        self,
        method: str,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = _auth_client(customer)
        url = f"/api/v1/orders/{order.order_number}"

        http_call = getattr(client, method)
        response = http_call(
            url,
            data={"status": "delivered", "status_history": []},
            format="json",
        )

        assert response.status_code == 405
        assert response.json()["code"] == "method_not_allowed"
        order.refresh_from_db()
        assert order.status == OrderStatus.PENDING_PAYMENT
        assert OrderStatusHistory.objects.filter(order=order).count() == 1

    def test_history_serializer_fields_are_strictly_read_only(self):
        serializer = OrderStatusHistorySerializer()
        for field_name, field in serializer.fields.items():
            assert field.read_only is True, f"El campo {field_name} debe ser read_only"


@pytest.mark.django_db
class TestHU31RNFSecurityAndPerformance:
    """RNF Seguridad (aislamiento multi-tenant y autenticación)
    y rendimiento O(1) queries.
    """

    def test_unauthenticated_request_returns_401(
        self,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = APIClient()

        response = client.get(f"/api/v1/orders/{order.order_number}/history")

        assert response.status_code == 401
        assert response.json()["code"] == "not_authenticated"

    def test_invalid_bearer_token_returns_401(
        self,
        customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer invalid.jwt.token")

        with patch(
            "apps.users.authentication.verify_session_token",
            side_effect=TokenVerificationFailed("Token inválido."),
        ):
            response = client.get(f"/api/v1/orders/{order.order_number}/history")

        assert response.status_code == 401
        assert response.json()["code"] == "authentication_failed"

    def test_other_customer_gets_404_not_found(
        self,
        customer: User,
        other_customer: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = _auth_client(other_customer)

        response = client.get(f"/api/v1/orders/{order.order_number}/history")

        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    def test_admin_cannot_read_foreign_customer_history_on_customer_endpoint(
        self,
        customer: User,
        admin_user: User,
        catalog_variant: ProductVariant,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        client = _auth_client(admin_user, role="admin")

        response = client.get(f"/api/v1/orders/{order.order_number}/history")

        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    def test_nonexistent_order_returns_404(self, customer: User):
        client = _auth_client(customer)

        response = client.get("/api/v1/orders/RM-999999/history")

        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    def test_history_endpoint_executes_in_constant_two_queries(
        self,
        customer: User,
        admin_user: User,
        catalog_variant: ProductVariant,
        django_assert_num_queries,
    ):
        order = _create_order_via_checkout(customer, catalog_variant)
        change_order_status(
            order=order,
            to_status=OrderStatus.PAYMENT_APPROVED,
            changed_by=None,
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.IN_PREPARATION,
            changed_by=admin_user,
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.SHIPPED,
            changed_by=admin_user,
        )
        change_order_status(
            order=order,
            to_status=OrderStatus.DELIVERED,
            changed_by=admin_user,
        )

        client = _auth_client(customer)
        url = f"/api/v1/orders/{order.order_number}/history"

        with django_assert_num_queries(2):
            response = client.get(url)

        assert response.status_code == 200
        assert len(response.json()) == 5
