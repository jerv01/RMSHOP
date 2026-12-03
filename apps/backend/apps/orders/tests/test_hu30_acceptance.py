from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.orders.models import Order, OrderStatus
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User

ALL_EXPECTED_ORDER_STATUSES: list[tuple[str, str]] = [
    ("pending_payment", "Pendiente de Pago"),
    ("payment_approved", "Pago aprobado"),
    ("payment_rejected", "Pago rechazado"),
    ("in_preparation", "En preparación"),
    ("shipped", "Enviado"),
    ("delivered", "Entregado"),
    ("cancelled", "Cancelado"),
]


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def customer(db: None) -> User:
    return User.objects.create(
        clerk_user_id="user_clerk_hu30_customer",
        email="customer.hu30@example.com",
        first_name="Laura",
        last_name="Gómez",
    )


@pytest.fixture
def other_customer(db: None) -> User:
    return User.objects.create(
        clerk_user_id="user_clerk_hu30_other",
        email="other.hu30@example.com",
        first_name="Carlos",
        last_name="Pérez",
    )


@pytest.fixture
def admin_user(db: None) -> User:
    return User.objects.create(
        clerk_user_id="user_clerk_hu30_admin",
        email="admin.hu30@example.com",
        first_name="Admin",
        last_name="RM",
    )


def _auth_as(client: APIClient, user: User, *, role: str | None = None) -> None:
    claims = ClerkClaims(
        sub=user.clerk_user_id,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        role=role,
    )
    client.force_authenticate(user=user, token=claims)


def _create_order(
    *,
    user: User,
    order_number: str,
    order_status: str = OrderStatus.PENDING_PAYMENT,
    subtotal: Decimal = Decimal("150000"),
    shipping_cost: Decimal = Decimal("10000"),
    total: Decimal = Decimal("160000"),
    recipient_name: str = "Laura Gómez",
    address_line: str = "Carrera 43A #1-50",
) -> Order:
    return Order.objects.create(
        user=user,
        order_number=order_number,
        status=order_status,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=total,
        municipality="Cali",
        address_line=address_line,
        recipient_name=recipient_name,
        phone="3001234567",
        payment_expires_at=timezone.now() + timedelta(minutes=30),
    )


@pytest.mark.django_db
class TestHU30AC1ViewCurrentOrderStatus:
    """AC-HU-30-1 (Camino feliz):
    Dado un pedido "Enviado" (y cualquiera de los 7 estados válidos), cuando el
    cliente lo consulta en detalle y lista, entonces ve el estado vigente con su
    etiqueta legible en español y sin discrepancias frente a la base de datos.
    """

    def test_ac_hu30_1_shipped_order_shows_enviado_in_detail_and_list(
        self,
        api_client: APIClient,
        customer: User,
    ) -> None:
        order = _create_order(
            user=customer,
            order_number="RM-3101",
            order_status=OrderStatus.SHIPPED,
            subtotal=Decimal("240000"),
            shipping_cost=Decimal("5000"),
            total=Decimal("245000"),
        )
        _auth_as(api_client, customer)

        detail_response = api_client.get(f"/api/v1/orders/{order.order_number}")
        list_response = api_client.get("/api/v1/orders")

        assert detail_response.status_code == status.HTTP_200_OK
        assert detail_response["Cache-Control"] == "no-store"
        detail_data = detail_response.json()
        assert detail_data["order_number"] == "RM-3101"
        assert detail_data["status"] == "shipped"
        assert detail_data["status_label"] == "Enviado"
        assert detail_data["subtotal"] == "240000"
        assert detail_data["shipping_cost"] == "5000"
        assert detail_data["total"] == "245000"
        assert detail_data["municipality"] == "Cali"
        assert detail_data["items"] == []
        assert detail_data["status_history"] == []

        assert list_response.status_code == status.HTTP_200_OK
        assert list_response["Cache-Control"] == "no-store"
        list_results = list_response.json()
        assert len(list_results) == 1
        assert list_results[0]["order_number"] == detail_data["order_number"]
        assert list_results[0]["status"] == detail_data["status"] == "shipped"
        assert list_results[0]["status_label"] == detail_data["status_label"] == "Enviado"

    @pytest.mark.parametrize(
        ("status_code", "expected_label"),
        ALL_EXPECTED_ORDER_STATUSES,
    )
    def test_ac_hu30_1_all_seven_business_statuses_match_db_list_and_detail(
        self,
        api_client: APIClient,
        customer: User,
        status_code: str,
        expected_label: str,
    ) -> None:
        order = _create_order(
            user=customer,
            order_number=f"RM-{status_code[:12].upper()}",
            order_status=status_code,
        )
        _auth_as(api_client, customer)

        detail_response = api_client.get(f"/api/v1/orders/{order.order_number}")
        list_response = api_client.get("/api/v1/orders")

        assert detail_response.status_code == status.HTTP_200_OK
        assert list_response.status_code == status.HTTP_200_OK

        detail_payload = detail_response.json()
        list_item = list_response.json()[0]

        order.refresh_from_db()
        assert order.status == status_code
        assert order.get_status_display() == expected_label

        # RNF: 0 discrepancias entre BD, lista y detalle + texto explícito legible
        assert detail_payload["status"] == list_item["status"] == order.status
        assert detail_payload["status_label"] == list_item["status_label"] == expected_label
        assert isinstance(detail_payload["status_label"], str)
        assert len(detail_payload["status_label"].strip()) > 0

    def test_detail_endpoint_supports_with_and_without_trailing_slash(
        self,
        api_client: APIClient,
        customer: User,
    ) -> None:
        _create_order(
            user=customer,
            order_number="RM-3102",
            order_status=OrderStatus.IN_PREPARATION,
        )
        _auth_as(api_client, customer)

        res_no_slash = api_client.get("/api/v1/orders/RM-3102")
        res_with_slash = api_client.get("/api/v1/orders/RM-3102/")

        assert res_no_slash.status_code == status.HTTP_200_OK
        assert res_with_slash.status_code == status.HTTP_200_OK
        assert res_no_slash.json() == res_with_slash.json()
        assert res_no_slash.json()["status_label"] == "En preparación"

    def test_detail_endpoint_executes_bounded_queries(
        self,
        api_client: APIClient,
        customer: User,
        django_assert_num_queries,
    ) -> None:
        _create_order(
            user=customer,
            order_number="RM-3103",
            order_status=OrderStatus.PAYMENT_APPROVED,
        )
        _auth_as(api_client, customer)

        # 3 queries constantes: Order + prefetch(items) + prefetch(status_history)
        with django_assert_num_queries(3):
            response = api_client.get("/api/v1/orders/RM-3103")

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["status_label"] == "Pago aprobado"

    def test_detail_endpoint_authenticates_via_clerk_bearer_token(
        self,
        api_client: APIClient,
        customer: User,
    ) -> None:
        _create_order(
            user=customer,
            order_number="RM-3104",
            order_status=OrderStatus.SHIPPED,
        )
        claims = ClerkClaims(
            sub=customer.clerk_user_id,
            email=customer.email,
            first_name=customer.first_name,
            last_name=customer.last_name,
            role=None,
        )

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=claims,
        ):
            response = api_client.get(
                "/api/v1/orders/RM-3104",
                HTTP_AUTHORIZATION="Bearer valid_clerk_jwt",
            )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["status"] == "shipped"
        assert response.json()["status_label"] == "Enviado"


@pytest.mark.django_db
class TestHU30AC2AccessDeniedForForeignOrUnauthenticatedOrder:
    """AC-HU-30-2 (Alternativo/Error):
    Dado un pedido que no pertenece al cliente, cuando intenta abrirlo, entonces
    se le deniega el acceso con HTTP 404 sin filtrar existencia ni datos ajenos.
    """

    def test_ac_hu30_2_denies_access_to_order_belonging_to_another_customer(
        self,
        api_client: APIClient,
        customer: User,
        other_customer: User,
    ) -> None:
        foreign_order = _create_order(
            user=other_customer,
            order_number="RM-3201",
            order_status=OrderStatus.SHIPPED,
            total=Decimal("520000"),
            recipient_name="Carlos Pérez",
            address_line="Dirección Secreta 123",
        )
        _auth_as(api_client, customer)

        response = api_client.get(f"/api/v1/orders/{foreign_order.order_number}")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        payload = response.json()
        assert payload == {
            "code": "not_found",
            "message": "No encontramos lo que buscas.",
            "fields": {},
        }
        raw_body = response.content.decode("utf-8")
        assert "Carlos Pérez" not in raw_body
        assert "Dirección Secreta 123" not in raw_body
        assert "520000" not in raw_body

    def test_ac_hu30_2_foreign_order_and_non_existent_order_return_identical_404(
        self,
        api_client: APIClient,
        customer: User,
        other_customer: User,
    ) -> None:
        _create_order(
            user=other_customer,
            order_number="RM-3202",
            order_status=OrderStatus.DELIVERED,
        )
        _auth_as(api_client, customer)

        foreign_res = api_client.get("/api/v1/orders/RM-3202")
        missing_res = api_client.get("/api/v1/orders/RM-9999")

        assert foreign_res.status_code == status.HTTP_404_NOT_FOUND
        assert missing_res.status_code == status.HTTP_404_NOT_FOUND
        assert foreign_res.json() == missing_res.json()

    def test_ac_hu30_2_admin_cannot_read_customer_order_on_customer_scoped_endpoint(
        self,
        api_client: APIClient,
        customer: User,
        admin_user: User,
    ) -> None:
        _create_order(
            user=customer,
            order_number="RM-3203",
            order_status=OrderStatus.PENDING_PAYMENT,
        )
        _auth_as(api_client, admin_user, role="admin")

        response = api_client.get("/api/v1/orders/RM-3203")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == "not_found"

    def test_ac_hu30_2_unauthenticated_user_receives_401(
        self,
        api_client: APIClient,
        customer: User,
    ) -> None:
        _create_order(
            user=customer,
            order_number="RM-3204",
            order_status=OrderStatus.SHIPPED,
        )

        response = api_client.get("/api/v1/orders/RM-3204")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json() == {
            "code": "not_authenticated",
            "message": "Debes iniciar sesión para continuar.",
            "fields": {},
        }

    def test_ac_hu30_2_invalid_token_receives_401_authentication_failed(
        self,
        api_client: APIClient,
        customer: User,
    ) -> None:
        _create_order(
            user=customer,
            order_number="RM-3205",
            order_status=OrderStatus.SHIPPED,
        )

        with patch(
            "apps.users.authentication.verify_session_token",
            side_effect=TokenVerificationFailed("Token inválido o expirado."),
        ):
            response = api_client.get(
                "/api/v1/orders/RM-3205",
                HTTP_AUTHORIZATION="Bearer expired_token",
            )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == "authentication_failed"


@pytest.mark.django_db
class TestHU30AC3RecentStatusChangeReflectedWithoutStaleCache:
    """AC-HU-30-3 (Caso límite):
    Dado un cambio de estado reciente, cuando el cliente recarga, entonces ve el
    nuevo estado inmediatamente sin caché obsoleto y con consistencia total entre
    lista y detalle.
    """

    def test_ac_hu30_3_status_updates_are_immediately_visible_on_reload(
        self,
        api_client: APIClient,
        customer: User,
    ) -> None:
        order = _create_order(
            user=customer,
            order_number="RM-3301",
            order_status=OrderStatus.IN_PREPARATION,
        )
        _auth_as(api_client, customer)

        initial_detail = api_client.get(f"/api/v1/orders/{order.order_number}")
        assert initial_detail.status_code == status.HTTP_200_OK
        assert initial_detail["Cache-Control"] == "no-store"
        assert initial_detail.json()["status"] == "in_preparation"
        assert initial_detail.json()["status_label"] == "En preparación"

        transitions: list[tuple[OrderStatus, str]] = [
            (OrderStatus.PAYMENT_APPROVED, "Pago aprobado"),
            (OrderStatus.SHIPPED, "Enviado"),
            (OrderStatus.DELIVERED, "Entregado"),
            (OrderStatus.PAYMENT_REJECTED, "Pago rechazado"),
            (OrderStatus.CANCELLED, "Cancelado"),
            (OrderStatus.PENDING_PAYMENT, "Pendiente de Pago"),
        ]

        for new_status, expected_label in transitions:
            order.status = new_status
            order.save(update_fields=["status", "updated_at"])

            reloaded_detail = api_client.get(f"/api/v1/orders/{order.order_number}")
            reloaded_list = api_client.get("/api/v1/orders")

            assert reloaded_detail.status_code == status.HTTP_200_OK
            assert reloaded_list.status_code == status.HTTP_200_OK
            assert reloaded_detail["Cache-Control"] == "no-store"
            assert reloaded_list["Cache-Control"] == "no-store"

            detail_json = reloaded_detail.json()
            list_item_json = reloaded_list.json()[0]

            assert detail_json["status"] == new_status.value
            assert detail_json["status_label"] == expected_label
            assert list_item_json["status"] == detail_json["status"]
            assert list_item_json["status_label"] == detail_json["status_label"]
