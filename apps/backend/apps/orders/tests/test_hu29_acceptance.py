import time
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.orders.models import Order, OrderStatus
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User

BOGOTA_TZ = ZoneInfo("America/Bogota")
ORDERS_URL = "/api/v1/orders"
ORDERS_URL_SLASH = "/api/v1/orders/"


def _make_order(
    *,
    user: User,
    order_number: str,
    status: str = OrderStatus.PENDING_PAYMENT,
    subtotal: Decimal = Decimal("100000"),
    shipping_cost: Decimal = Decimal("5000"),
    total: Decimal = Decimal("105000"),
) -> Order:
    return Order.objects.create(
        user=user,
        order_number=order_number,
        status=status,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=total,
        municipality="Cali",
        address_line="Calle 10 # 20-30",
        recipient_name="Camila Herrera",
        phone="3001234567",
        payment_expires_at=timezone.now() + timedelta(minutes=30),
    )


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def customer() -> User:
    return User.objects.create(
        clerk_user_id="user_hu29_customer_main",
        email="camila.herrera@rmshop.co",
        first_name="Camila",
        last_name="Herrera",
    )


@pytest.fixture
def other_customer() -> User:
    return User.objects.create(
        clerk_user_id="user_hu29_customer_other",
        email="andres.castro@rmshop.co",
        first_name="Andrés",
        last_name="Castro",
    )


@pytest.fixture
def auth_client(api_client: APIClient, customer: User) -> APIClient:
    claims = ClerkClaims(
        sub=customer.clerk_user_id,
        email=customer.email,
        role=None,
    )
    api_client.force_authenticate(user=customer, token=claims)
    return api_client


@pytest.mark.django_db
class TestHU29AC1HappyPath:
    """AC-HU-29-1: Dado un cliente con pedidos, cuando abre 'Mis pedidos',
    entonces ve la lista con fecha, total y estado ordenada del más reciente al más antiguo.
    """

    def test_customer_with_orders_sees_date_total_status_sorted_newest_first(
        self,
        auth_client: APIClient,
        customer: User,
    ) -> None:
        with freeze_time("2026-12-01T10:30:00-05:00"):
            _make_order(
                user=customer,
                order_number="RM-0001",
                status=OrderStatus.DELIVERED,
                subtotal=Decimal("85000"),
                shipping_cost=Decimal("10000"),
                total=Decimal("95000"),
            )
        with freeze_time("2026-12-02T13:00:00-05:00"):
            _make_order(
                user=customer,
                order_number="RM-0002",
                status=OrderStatus.SHIPPED,
                subtotal=Decimal("140000"),
                shipping_cost=Decimal("15000"),
                total=Decimal("155000"),
            )

        response = auth_client.get(ORDERS_URL)

        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        payload = response.json()
        assert len(payload) == 2

        first, second = payload
        assert set(first.keys()) == {
            "order_number",
            "created_at",
            "total",
            "status",
            "status_label",
        }
        assert first == {
            "order_number": "RM-0002",
            "created_at": "2026-12-02T13:00:00-05:00",
            "total": "155000",
            "status": "shipped",
            "status_label": "Enviado",
        }
        assert second == {
            "order_number": "RM-0001",
            "created_at": "2026-12-01T10:30:00-05:00",
            "total": "95000",
            "status": "delivered",
            "status_label": "Entregado",
        }

    def test_endpoint_supports_both_with_and_without_trailing_slash(
        self,
        auth_client: APIClient,
        customer: User,
    ) -> None:
        _make_order(
            user=customer,
            order_number="RM-0050",
            status=OrderStatus.PAYMENT_APPROVED,
            total=Decimal("120000"),
        )

        res_no_slash = auth_client.get(ORDERS_URL)
        res_with_slash = auth_client.get(ORDERS_URL_SLASH)

        assert res_no_slash.status_code == 200
        assert res_with_slash.status_code == 200
        assert res_no_slash.json() == res_with_slash.json()

    def test_all_seven_order_statuses_render_expected_spanish_labels(
        self,
        auth_client: APIClient,
        customer: User,
    ) -> None:
        expected_statuses = [
            ("pending_payment", "Pendiente de Pago"),
            ("payment_approved", "Pago aprobado"),
            ("payment_rejected", "Pago rechazado"),
            ("in_preparation", "En preparación"),
            ("shipped", "Enviado"),
            ("delivered", "Entregado"),
            ("cancelled", "Cancelado"),
        ]
        base_time = datetime(2026, 11, 1, 8, 0, 0, tzinfo=BOGOTA_TZ)

        for idx, (status_code, _) in enumerate(expected_statuses, start=1):
            with freeze_time(base_time + timedelta(hours=idx)):
                _make_order(
                    user=customer,
                    order_number=f"RM-070{idx}",
                    status=status_code,
                    total=Decimal(str(idx * 25000)),
                )

        response = auth_client.get(ORDERS_URL)

        assert response.status_code == 200
        results = response.json()
        assert len(results) == 7

        returned_pairs = [(item["status"], item["status_label"]) for item in results]
        assert returned_pairs == list(reversed(expected_statuses))


@pytest.mark.django_db
class TestHU29AC2EmptyState:
    """AC-HU-29-2: Dado un cliente sin pedidos, cuando abre la lista,
    entonces la API retorna [] para mostrar 'Aún no tienes pedidos'.
    """

    def test_customer_without_orders_receives_empty_list(
        self,
        auth_client: APIClient,
        other_customer: User,
    ) -> None:
        _make_order(
            user=other_customer,
            order_number="RM-8888",
            status=OrderStatus.SHIPPED,
            total=Decimal("210000"),
        )

        response = auth_client.get(ORDERS_URL)

        assert response.status_code == 200
        assert response.json() == []


@pytest.mark.django_db
class TestHU29AC3HighVolume:
    """AC-HU-29-3: Dado un cliente con muchos pedidos, cuando abre la lista,
    entonces se muestran todos sin pérdida ni duplicados (más reciente primero).
    """

    def test_returns_all_45_orders_without_loss_or_duplicates_newest_first(
        self,
        auth_client: APIClient,
        customer: User,
    ) -> None:
        base_time = datetime(2026, 6, 1, 12, 0, 0, tzinfo=BOGOTA_TZ)
        created_numbers: list[str] = []

        for idx in range(1, 46):
            with freeze_time(base_time + timedelta(hours=idx)):
                order = _make_order(
                    user=customer,
                    order_number=f"RM-{idx:04d}",
                    status=OrderStatus.PAYMENT_APPROVED,
                    total=Decimal(str(50000 + idx * 1000)),
                )
                created_numbers.append(order.order_number)

        expected_ordered_numbers = list(reversed(created_numbers))

        response = auth_client.get(ORDERS_URL)
        assert response.status_code == 200
        payload = response.json()

        returned_numbers = [item["order_number"] for item in payload]
        assert len(returned_numbers) == 45
        assert len(set(returned_numbers)) == 45
        assert returned_numbers == expected_ordered_numbers


@pytest.mark.django_db
class TestHU29SecurityAndIsolationRNF:
    """RNF Seguridad: Un cliente nunca ve pedidos de otro (0 fugas) y acceso autenticado."""

    def test_unauthenticated_request_returns_401_not_authenticated(
        self,
        api_client: APIClient,
    ) -> None:
        response = api_client.get(ORDERS_URL)

        assert response.status_code == 401
        assert response.json() == {
            "code": "not_authenticated",
            "message": "Debes iniciar sesión para continuar.",
            "fields": {},
        }

    def test_invalid_bearer_token_returns_401_authentication_failed(
        self,
        api_client: APIClient,
    ) -> None:
        with patch(
            "apps.users.authentication.verify_session_token",
            side_effect=TokenVerificationFailed("Invalid token"),
        ):
            response = api_client.get(
                ORDERS_URL,
                HTTP_AUTHORIZATION="Bearer invalid.token.value",
            )

        assert response.status_code == 401
        body = response.json()
        assert body["code"] == "authentication_failed"
        assert "message" in body
        assert body["fields"] == {}

    def test_customer_cannot_leak_other_customer_orders_via_query_params(
        self,
        auth_client: APIClient,
        customer: User,
        other_customer: User,
    ) -> None:
        _make_order(
            user=customer,
            order_number="RM-OWN1",
            status=OrderStatus.PAYMENT_APPROVED,
            total=Decimal("130000"),
        )
        _make_order(
            user=other_customer,
            order_number="RM-OTHER1",
            status=OrderStatus.SHIPPED,
            total=Decimal("990000"),
        )

        response = auth_client.get(
            ORDERS_URL,
            {
                "user": other_customer.id,
                "user_id": other_customer.id,
                "clerk_user_id": other_customer.clerk_user_id,
                "email": other_customer.email,
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert [item["order_number"] for item in payload] == ["RM-OWN1"]

    def test_admin_user_querying_customer_orders_endpoint_only_sees_own_orders(
        self,
        api_client: APIClient,
        other_customer: User,
    ) -> None:
        admin_user = User.objects.create(
            clerk_user_id="user_hu29_admin",
            email="admin@rmshop.co",
            first_name="Admin",
            last_name="RM",
        )
        _make_order(
            user=other_customer,
            order_number="RM-CUST99",
            status=OrderStatus.DELIVERED,
            total=Decimal("250000"),
        )

        admin_claims = ClerkClaims(
            sub=admin_user.clerk_user_id,
            email=admin_user.email,
            role="admin",
        )
        api_client.force_authenticate(user=admin_user, token=admin_claims)

        response = api_client.get(ORDERS_URL)

        assert response.status_code == 200
        assert response.json() == []


@pytest.mark.django_db
class TestHU29PerformanceRNF:
    """RNF Rendimiento: La lista carga en 3 segundos o menos y sin N+1 queries."""

    def test_loads_50_orders_in_single_query_and_under_three_seconds(
        self,
        auth_client: APIClient,
        customer: User,
        django_assert_num_queries,
    ) -> None:
        expires_at = timezone.now() + timedelta(minutes=30)
        Order.objects.bulk_create(
            [
                Order(
                    user=customer,
                    order_number=f"RM-PERF-{idx:03d}",
                    status=OrderStatus.SHIPPED,
                    subtotal=Decimal("100000"),
                    shipping_cost=Decimal("10000"),
                    total=Decimal("110000"),
                    municipality="Cali",
                    address_line="Calle 10 # 20-30",
                    recipient_name="Camila Herrera",
                    phone="3001234567",
                    payment_expires_at=expires_at,
                )
                for idx in range(1, 51)
            ]
        )

        start = time.perf_counter()
        with django_assert_num_queries(1):
            response = auth_client.get(ORDERS_URL)
        elapsed = time.perf_counter() - start

        assert response.status_code == 200
        payload = response.json()
        assert len(payload) == 50
        assert elapsed < 3.0
