import time
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.orders.models import Order, OrderStatus
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User

ADMIN_ORDERS_URL = "/api/v1/admin/orders"
ADMIN_ORDERS_URL_SLASH = "/api/v1/admin/orders/"


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def admin_user(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu39_admin",
        email="admin.hu39@rmshop.co",
        first_name="Admin",
        last_name="RM",
    )


@pytest.fixture
def customer_user(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu39_customer_1",
        email="ana.perez@rmshop.co",
        first_name="Ana",
        last_name="Pérez",
    )


@pytest.fixture
def second_customer_user(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu39_customer_2",
        email="carlos.gomez@rmshop.co",
        first_name="",
        last_name="",
    )


def _auth_as_admin(client: APIClient, admin: User) -> None:
    client.force_authenticate(
        user=admin,
        token=ClerkClaims(
            sub=admin.clerk_user_id,
            email=admin.email,
            role="admin",
        ),
    )


def _auth_as_customer(
    client: APIClient,
    customer: User,
    *,
    role: str | None = None,
) -> None:
    client.force_authenticate(
        user=customer,
        token=ClerkClaims(
            sub=customer.clerk_user_id,
            email=customer.email,
            role=role,
        ),
    )


def _create_order(
    *,
    user: User,
    order_number: str,
    status: str = OrderStatus.PENDING_PAYMENT,
    total: int = 155000,
) -> Order:
    return Order.objects.create(
        user=user,
        order_number=order_number,
        status=status,
        subtotal=total - 15000,
        shipping_cost=15000,
        total=total,
        municipality="Cali",
        address_line="Carrera 11 # 18-30",
        recipient_name="Destinatario RM",
        phone="3112223344",
        payment_expires_at=timezone.now() + timedelta(minutes=15),
    )


@pytest.mark.django_db
class TestHU39AC1AdminListOrdersHappyPath:
    """AC-HU-39-1 (Camino feliz):
    Dados pedidos existentes de distintos clientes, cuando el administrador
    abre "Pedidos", entonces ve la lista con cliente, fecha, total y estado,
    ordenada del más reciente al más antiguo y filtrable por los 7 estados.
    """

    def test_admin_lists_all_orders_from_multiple_customers_ordered_newest_first(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
        second_customer_user: User,
    ):
        _auth_as_admin(api_client, admin_user)

        older_order = _create_order(
            user=customer_user,
            order_number="RM-1001",
            status=OrderStatus.PENDING_PAYMENT,
            total=95000,
        )
        newer_order = _create_order(
            user=second_customer_user,
            order_number="RM-1002",
            status=OrderStatus.SHIPPED,
            total=155000,
        )
        base_time = timezone.now()
        Order.objects.filter(pk=older_order.pk).update(
            created_at=base_time - timedelta(days=1),
        )
        Order.objects.filter(pk=newer_order.pk).update(
            created_at=base_time - timedelta(hours=1),
        )

        response = api_client.get(ADMIN_ORDERS_URL)

        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        body = response.json()
        assert body["count"] == 2
        assert body["next"] is None
        assert body["previous"] is None
        assert body["message"] is None
        assert len(body["results"]) == 2

        first, second = body["results"]
        assert first["order_number"] == "RM-1002"
        assert first["total"] == "155000"
        assert first["status"] == OrderStatus.SHIPPED
        assert first["status_label"] == "Enviado"
        assert first["created_at"] is not None
        assert first["customer"] == {
            "id": second_customer_user.id,
            "email": "carlos.gomez@rmshop.co",
            "first_name": "",
            "last_name": "",
            "full_name": "carlos.gomez@rmshop.co",
        }

        assert second["order_number"] == "RM-1001"
        assert second["total"] == "95000"
        assert second["status"] == OrderStatus.PENDING_PAYMENT
        assert second["status_label"] == "Pendiente de Pago"
        assert second["created_at"] is not None
        assert second["customer"] == {
            "id": customer_user.id,
            "email": "ana.perez@rmshop.co",
            "first_name": "Ana",
            "last_name": "Pérez",
            "full_name": "Ana Pérez",
        }

    @pytest.mark.parametrize(
        ("status_code_value", "expected_label"),
        [
            (OrderStatus.PENDING_PAYMENT, "Pendiente de Pago"),
            (OrderStatus.PAYMENT_APPROVED, "Pago aprobado"),
            (OrderStatus.PAYMENT_REJECTED, "Pago rechazado"),
            (OrderStatus.IN_PREPARATION, "En preparación"),
            (OrderStatus.SHIPPED, "Enviado"),
            (OrderStatus.DELIVERED, "Entregado"),
            (OrderStatus.CANCELLED, "Cancelado"),
        ],
    )
    def test_admin_can_list_and_filter_each_of_the_seven_official_statuses(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
        status_code_value: str,
        expected_label: str,
    ):
        _auth_as_admin(api_client, admin_user)

        for idx, (st_value, _) in enumerate(OrderStatus.choices, start=1):
            _create_order(
                user=customer_user,
                order_number=f"RM-700{idx}",
                status=st_value,
            )

        response = api_client.get(ADMIN_ORDERS_URL, {"status": status_code_value})

        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        assert body["message"] is None
        assert len(body["results"]) == 1
        assert body["results"][0]["status"] == status_code_value
        assert body["results"][0]["status_label"] == expected_label

    def test_endpoint_responds_with_and_without_trailing_slash(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
    ):
        _auth_as_admin(api_client, admin_user)
        _create_order(user=customer_user, order_number="RM-1010")

        res_no_slash = api_client.get(ADMIN_ORDERS_URL)
        res_with_slash = api_client.get(ADMIN_ORDERS_URL_SLASH)

        assert res_no_slash.status_code == 200
        assert res_with_slash.status_code == 200
        assert res_no_slash.json()["count"] == 1
        assert res_with_slash.json()["count"] == 1


@pytest.mark.django_db
class TestHU39AC2EmptyAdminOrdersList:
    """AC-HU-39-2 (Alternativo/Error):
    Dado que no hay pedidos (o el filtro no coincide), cuando el administrador
    abre la lista, entonces ve "No hay pedidos".
    """

    def test_returns_no_hay_pedidos_message_when_database_has_no_orders(
        self,
        api_client: APIClient,
        admin_user: User,
    ):
        _auth_as_admin(api_client, admin_user)

        response = api_client.get(ADMIN_ORDERS_URL)

        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        assert response.json() == {
            "count": 0,
            "next": None,
            "previous": None,
            "results": [],
            "message": "No hay pedidos",
        }

    def test_returns_no_hay_pedidos_when_status_filter_matches_no_orders(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
    ):
        _auth_as_admin(api_client, admin_user)
        _create_order(
            user=customer_user,
            order_number="RM-2001",
            status=OrderStatus.PENDING_PAYMENT,
        )

        response = api_client.get(ADMIN_ORDERS_URL, {"status": OrderStatus.DELIVERED})

        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 0
        assert body["results"] == []
        assert body["message"] == "No hay pedidos"


@pytest.mark.django_db
class TestHU39AC3PaginationAndValidation:
    """AC-HU-39-3 (Caso límite):
    Dada una lista extensa de pedidos (45+), cuando se consulta, entonces se
    muestra paginada sin pérdida ni duplicados.
    """

    def test_paginates_45_orders_across_3_pages_without_loss_or_duplicates(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
    ):
        _auth_as_admin(api_client, admin_user)
        expected_order_numbers = [f"RM-{3000 + i}" for i in range(1, 46)]
        for order_number in expected_order_numbers:
            _create_order(user=customer_user, order_number=order_number)

        page1 = api_client.get(ADMIN_ORDERS_URL, {"page": 1}).json()
        page2 = api_client.get(ADMIN_ORDERS_URL, {"page": 2}).json()
        page3 = api_client.get(ADMIN_ORDERS_URL, {"page": 3}).json()

        assert page1["count"] == 45
        assert len(page1["results"]) == 20
        assert page1["next"] is not None
        assert page1["previous"] is None
        assert page1["message"] is None

        assert len(page2["results"]) == 20
        assert page2["next"] is not None
        assert page2["previous"] is not None

        assert len(page3["results"]) == 5
        assert page3["next"] is None
        assert page3["previous"] is not None

        collected = [
            item["order_number"] for page in (page1, page2, page3) for item in page["results"]
        ]
        assert len(collected) == 45
        assert len(set(collected)) == 45
        assert set(collected) == set(expected_order_numbers)

    def test_respects_custom_page_size_and_caps_at_max_page_size_100(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
    ):
        _auth_as_admin(api_client, admin_user)
        for idx in range(105):
            _create_order(user=customer_user, order_number=f"RM-4{idx:03d}")

        custom_res = api_client.get(ADMIN_ORDERS_URL, {"page_size": 10})
        assert custom_res.status_code == 200
        assert len(custom_res.json()["results"]) == 10

        capped_res = api_client.get(ADMIN_ORDERS_URL, {"page_size": 250})
        assert capped_res.status_code == 200
        assert len(capped_res.json()["results"]) == 100

    def test_out_of_range_page_returns_404_not_found(
        self,
        api_client: APIClient,
        admin_user: User,
        customer_user: User,
    ):
        _auth_as_admin(api_client, admin_user)
        _create_order(user=customer_user, order_number="RM-4999")

        response = api_client.get(ADMIN_ORDERS_URL, {"page": 99})

        assert response.status_code == 404
        body = response.json()
        assert body["code"] == "not_found"

    def test_invalid_status_filter_returns_400_validation_error(
        self,
        api_client: APIClient,
        admin_user: User,
    ):
        _auth_as_admin(api_client, admin_user)

        response = api_client.get(ADMIN_ORDERS_URL, {"status": "estado_invalido"})

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == "validation_error"
        assert "status" in body["fields"]


@pytest.mark.django_db
class TestHU39RNFSecurityAndPerformance:
    """RNF Seguridad (RBAC: solo administradores ven todos los pedidos)
    y RNF Rendimiento (<= 3 segundos y sin N+1 queries).
    """

    def test_unauthenticated_request_returns_401_not_authenticated(
        self,
        api_client: APIClient,
    ):
        response = api_client.get(ADMIN_ORDERS_URL)

        assert response.status_code == 401
        assert response.json()["code"] == "not_authenticated"

    def test_invalid_bearer_token_returns_401_authentication_failed(
        self,
        api_client: APIClient,
    ):
        with patch(
            "apps.users.authentication.verify_session_token",
            side_effect=TokenVerificationFailed("Token de sesión inválido."),
        ):
            response = api_client.get(
                ADMIN_ORDERS_URL,
                HTTP_AUTHORIZATION="Bearer invalid_token",
            )

        assert response.status_code == 401
        assert response.json()["code"] == "authentication_failed"

    @pytest.mark.parametrize("non_admin_role", [None, "customer"])
    def test_non_admin_customer_returns_403_permission_denied(
        self,
        api_client: APIClient,
        customer_user: User,
        non_admin_role: str | None,
    ):
        _auth_as_customer(api_client, customer_user, role=non_admin_role)

        response = api_client.get(ADMIN_ORDERS_URL)

        assert response.status_code == 403
        assert response.json()["code"] == "permission_denied"

    def test_loads_50_orders_from_distinct_users_in_2_queries_and_under_3_seconds(
        self,
        api_client: APIClient,
        admin_user: User,
        django_assert_num_queries,
    ):
        _auth_as_admin(api_client, admin_user)

        for idx in range(50):
            customer = User.objects.create(
                clerk_user_id=f"user_hu39_perf_{idx}",
                email=f"perf{idx}@rmshop.co",
                first_name=f"Cliente{idx}",
                last_name="RM",
            )
            _create_order(
                user=customer,
                order_number=f"RM-5{idx:03d}",
                status=OrderStatus.PAYMENT_APPROVED,
            )

        start = time.monotonic()
        with django_assert_num_queries(2):
            response = api_client.get(ADMIN_ORDERS_URL, {"page_size": 50})
        elapsed = time.monotonic() - start

        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 50
        assert len(body["results"]) == 50
        assert elapsed < 3.0
