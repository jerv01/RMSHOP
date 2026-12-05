import time
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.orders.models import Order, OrderStatus, OrderStatusHistory
from apps.orders.serializers import AdminOrderStatusHistorySerializer
from apps.orders.services import order_status_changed
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def admin_user():
    return User.objects.create(
        clerk_user_id="user_hu41_admin",
        email="admin.hu41@rmshop.co",
        first_name="Laura",
        last_name="Admin",
    )


@pytest.fixture
def customer_user():
    return User.objects.create(
        clerk_user_id="user_hu41_customer",
        email="cliente.hu41@rmshop.co",
        first_name="Carlos",
        last_name="Cliente",
    )


def _auth_admin(client: APIClient, user: User) -> None:
    client.force_authenticate(
        user=user,
        token=ClerkClaims(sub=user.clerk_user_id, email=user.email, role="admin"),
    )


def _auth_customer(client: APIClient, user: User, role: str | None = None) -> None:
    client.force_authenticate(
        user=user,
        token=ClerkClaims(sub=user.clerk_user_id, email=user.email, role=role),
    )


def _create_order(*, user: User, order_number: str, status: str) -> Order:
    order = Order.objects.create(
        user=user,
        order_number=order_number,
        status=status,
        subtotal=Decimal("85000.00"),
        shipping_cost=Decimal("10000.00"),
        total=Decimal("95000.00"),
        municipality="Cali",
        address_line="Carrera 11 # 22-33",
        recipient_name="Carlos Cliente",
        phone="3109876543",
        payment_expires_at=timezone.now() + timedelta(minutes=15),
    )
    OrderStatusHistory.objects.create(
        order=order,
        from_status="",
        to_status=OrderStatus.PENDING_PAYMENT,
        changed_by=user,
        note="Pedido creado",
    )
    if status != OrderStatus.PENDING_PAYMENT:
        OrderStatusHistory.objects.create(
            order=order,
            from_status=OrderStatus.PENDING_PAYMENT,
            to_status=status,
            changed_by=None,
            note="Cambio automático previo",
        )
    return order


def test_ac_hu41_1_admin_moves_approved_order_to_in_preparation_and_customer_sees_it(
    api_client, admin_user, customer_user
):
    """
    AC-HU-41-1: Dado un pedido con pago aprobado, cuando el administrador cambia
    su estado a "En preparación", el sistema actualiza el estado, registra quién y
    cuándo hizo el cambio, y el cliente visualiza el nuevo estado en su historial
    en menos de 5 segundos.
    """
    order = _create_order(
        user=customer_user,
        order_number="RM-20260610-0001",
        status=OrderStatus.PAYMENT_APPROVED,
    )
    _auth_admin(api_client, admin_user)

    started_at = time.monotonic()
    response = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": OrderStatus.IN_PREPARATION, "note": "Empacando pedido"},
        format="json",
    )

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.data["order_number"] == order.order_number
    assert response.data["status"] == OrderStatus.IN_PREPARATION
    assert response.data["status_label"] == "En preparación"

    latest_history_payload = response.data["status_history"][-1]
    assert latest_history_payload["from_status"] == OrderStatus.PAYMENT_APPROVED
    assert latest_history_payload["to_status"] == OrderStatus.IN_PREPARATION
    assert latest_history_payload["to_status_label"] == "En preparación"
    assert latest_history_payload["note"] == "Empacando pedido"
    assert latest_history_payload["is_automatic"] is False
    assert latest_history_payload["created_at"] is not None

    db_history = order.status_history.order_by("created_at", "id").last()
    assert db_history is not None
    assert db_history.changed_by_id == admin_user.id
    assert db_history.from_status == OrderStatus.PAYMENT_APPROVED
    assert db_history.to_status == OrderStatus.IN_PREPARATION
    assert db_history.created_at is not None

    customer_client = APIClient()
    _auth_customer(customer_client, customer_user)

    detail_res = customer_client.get(f"/api/v1/orders/{order.order_number}/")
    list_res = customer_client.get("/api/v1/orders/")
    elapsed_seconds = time.monotonic() - started_at

    assert elapsed_seconds < 5.0
    assert detail_res.status_code == 200
    assert detail_res.data["status"] == OrderStatus.IN_PREPARATION
    assert detail_res.data["status_label"] == "En preparación"

    assert list_res.status_code == 200
    assert list_res.data[0]["order_number"] == order.order_number
    assert list_res.data[0]["status"] == OrderStatus.IN_PREPARATION
    assert list_res.data[0]["status_label"] == "En preparación"


@pytest.mark.parametrize("admin_is_owner", [True, False])
def test_admin_history_origin_for_owner_and_non_owner(
    api_client, admin_user, customer_user, admin_is_owner
):
    order = _create_order(
        user=customer_user,
        order_number="RM-ORIGIN-ADMIN",
        status=OrderStatus.PAYMENT_APPROVED,
    )
    actor = customer_user if admin_is_owner else admin_user
    _auth_admin(api_client, actor)
    initial_history = list(order.status_history.values())

    for target in [OrderStatus.IN_PREPARATION, OrderStatus.SHIPPED, OrderStatus.DELIVERED]:
        response = api_client.patch(
            f"/api/v1/admin/orders/{order.order_number}/status",
            {"status": target},
            format="json",
        )
        assert response.status_code == 200
        entry = response.data["status_history"][-1]
        assert entry["origin"] == "Administrador"
        assert entry["is_automatic"] is False
        assert order.status_history.latest("id").changed_by_id == actor.id

    # El origen describe la acción histórica, no el rol de quien consulta después.
    _auth_admin(api_client, admin_user)
    detail = api_client.get(f"/api/v1/admin/orders/{order.order_number}")
    assert detail.status_code == 200
    assert [entry["origin"] for entry in detail.data["status_history"]] == [
        "Cliente",
        "Sistema",
        "Administrador",
        "Administrador",
        "Administrador",
    ]
    assert (
        list(order.status_history.filter(id__in=[h["id"] for h in initial_history]).values())
        == initial_history
    )


@pytest.mark.parametrize(
    "target", [OrderStatus.IN_PREPARATION, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
)
def test_admin_history_keeps_system_origin_without_actor(customer_user, target):
    order = _create_order(
        user=customer_user, order_number="RM-ORIGIN-SYSTEM", status=OrderStatus.PAYMENT_APPROVED
    )
    entry = OrderStatusHistory.objects.create(
        order=order, from_status=OrderStatus.PAYMENT_APPROVED, to_status=target, changed_by=None
    )
    data = AdminOrderStatusHistorySerializer(entry).data
    assert data["origin"] == "Sistema"
    assert data["is_automatic"] is True


def test_owner_creation_and_voluntary_cancellation_keep_customer_origin(api_client, customer_user):
    order = _create_order(
        user=customer_user, order_number="RM-ORIGIN-CUSTOMER", status=OrderStatus.PENDING_PAYMENT
    )
    _auth_admin(api_client, customer_user)
    response = api_client.post(
        f"/api/v1/orders/{order.order_number}/cancel", {"confirmed": True}, format="json"
    )
    assert response.status_code == 200
    detail = api_client.get(f"/api/v1/admin/orders/{order.order_number}")
    assert detail.status_code == 200
    assert [entry["origin"] for entry in detail.data["status_history"]] == ["Cliente", "Cliente"]
    assert all(entry.changed_by_id == customer_user.id for entry in order.status_history.all())


def test_ac_hu41_1_full_manual_progression_and_no_trailing_slash(
    api_client, admin_user, customer_user
):
    order = _create_order(
        user=customer_user,
        order_number="RM-20260610-0002",
        status=OrderStatus.PAYMENT_APPROVED,
    )
    _auth_admin(api_client, admin_user)

    r1 = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status",
        {"status": OrderStatus.IN_PREPARATION, "note": "Paso 1"},
        format="json",
    )
    assert r1.status_code == 200
    assert r1.data["status"] == OrderStatus.IN_PREPARATION

    r2 = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": OrderStatus.SHIPPED, "note": "Paso 2"},
        format="json",
    )
    assert r2.status_code == 200
    assert r2.data["status"] == OrderStatus.SHIPPED
    assert r2.data["status_label"] == "Enviado"

    r3 = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": OrderStatus.DELIVERED, "note": "Paso 3"},
        format="json",
    )
    assert r3.status_code == 200
    assert r3.data["status"] == OrderStatus.DELIVERED
    assert r3.data["status_label"] == "Entregado"
    assert len(r3.data["status_history"]) == 5


@pytest.mark.parametrize(
    "initial_status",
    [
        OrderStatus.PENDING_PAYMENT,
        OrderStatus.CANCELLED,
        OrderStatus.PAYMENT_REJECTED,
    ],
)
def test_ac_hu41_2_rejects_moving_pending_or_cancelled_order_to_shipped(
    api_client, admin_user, customer_user, initial_status
):
    """
    AC-HU-41-2: Dado un pedido pendiente o cancelado, cuando el administrador intenta
    pasarlo a "Enviado", entonces se rechaza y no cambia el estado ni el historial.
    """
    order = _create_order(
        user=customer_user,
        order_number=f"RM-20260610-{initial_status[:4].upper()}",
        status=initial_status,
    )
    initial_history_count = order.status_history.count()
    _auth_admin(api_client, admin_user)

    response = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": OrderStatus.SHIPPED},
        format="json",
    )

    assert response.status_code == 400
    assert response.data["code"] == "invalid_status_transition"
    assert "no puede pasar de" in response.data["message"].lower()

    order.refresh_from_db()
    assert order.status == initial_status
    assert order.status_history.count() == initial_history_count


@pytest.mark.parametrize(
    "target_status",
    [
        OrderStatus.IN_PREPARATION,
        OrderStatus.SHIPPED,
        OrderStatus.DELIVERED,
    ],
)
def test_ac_hu41_3_delivered_order_cannot_change_to_any_other_status(
    api_client, admin_user, customer_user, target_status
):
    """
    AC-HU-41-3: Dado un pedido "Entregado", cuando se intenta cambiar su estado,
    el sistema bloquea la operación sin mutar el pedido ni su historial.
    """
    order = _create_order(
        user=customer_user,
        order_number=f"RM-20260610-D{target_status[:3].upper()}",
        status=OrderStatus.DELIVERED,
    )
    initial_history_count = order.status_history.count()
    _auth_admin(api_client, admin_user)

    response = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": target_status},
        format="json",
    )

    assert response.status_code == 400
    assert response.data["code"] == "invalid_status_transition"

    order.refresh_from_db()
    assert order.status == OrderStatus.DELIVERED
    assert order.status_history.count() == initial_history_count


@pytest.mark.parametrize(
    "invalid_status",
    [
        OrderStatus.PENDING_PAYMENT,
        OrderStatus.PAYMENT_APPROVED,
        OrderStatus.PAYMENT_REJECTED,
        OrderStatus.CANCELLED,
        "desconocido",
        "",
    ],
)
def test_hu41_rejects_non_manual_or_unknown_status_in_payload(
    api_client, admin_user, customer_user, invalid_status
):
    order = _create_order(
        user=customer_user,
        order_number="RM-20260610-0010",
        status=OrderStatus.PAYMENT_APPROVED,
    )
    _auth_admin(api_client, admin_user)

    response = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": invalid_status},
        format="json",
    )

    assert response.status_code == 400
    assert response.data["code"] == "validation_error"
    assert "status" in response.data["fields"]

    order.refresh_from_db()
    assert order.status == OrderStatus.PAYMENT_APPROVED


@pytest.mark.parametrize(
    ("current_status", "target_status"),
    [
        (OrderStatus.PAYMENT_APPROVED, OrderStatus.SHIPPED),
        (OrderStatus.PAYMENT_APPROVED, OrderStatus.DELIVERED),
        (OrderStatus.IN_PREPARATION, OrderStatus.DELIVERED),
        (OrderStatus.SHIPPED, OrderStatus.IN_PREPARATION),
    ],
)
def test_hu41_rejects_skipping_or_rolling_back_states(
    api_client, admin_user, customer_user, current_status, target_status
):
    order = _create_order(
        user=customer_user,
        order_number="RM-20260610-0011",
        status=current_status,
    )
    _auth_admin(api_client, admin_user)

    response = api_client.patch(
        f"/api/v1/admin/orders/{order.order_number}/status/",
        {"status": target_status},
        format="json",
    )

    assert response.status_code == 400
    assert response.data["code"] == "invalid_status_transition"

    order.refresh_from_db()
    assert order.status == current_status


def test_hu41_returns_404_when_order_does_not_exist(api_client, admin_user):
    _auth_admin(api_client, admin_user)

    response = api_client.patch(
        "/api/v1/admin/orders/RM-99999999-9999/status/",
        {"status": OrderStatus.IN_PREPARATION},
        format="json",
    )

    assert response.status_code == 404
    assert response.data == {
        "code": "not_found",
        "message": "Pedido no encontrado",
        "fields": {},
    }


def test_hu41_rbac_rejects_unauthenticated_invalid_token_and_customer_role(
    api_client, customer_user
):
    order = _create_order(
        user=customer_user,
        order_number="RM-20260610-0012",
        status=OrderStatus.PAYMENT_APPROVED,
    )
    url = f"/api/v1/admin/orders/{order.order_number}/status/"

    unauth_res = api_client.patch(
        url,
        {"status": OrderStatus.IN_PREPARATION},
        format="json",
    )
    assert unauth_res.status_code == 401
    assert unauth_res.data["code"] == "not_authenticated"

    with patch(
        "apps.users.authentication.verify_session_token",
        side_effect=TokenVerificationFailed("Invalid token"),
    ):
        invalid_res = api_client.patch(
            url,
            {"status": OrderStatus.IN_PREPARATION},
            format="json",
            HTTP_AUTHORIZATION="Bearer invalid-token",
        )
    assert invalid_res.status_code == 401
    assert invalid_res.data["code"] == "authentication_failed"

    for role in (None, "customer"):
        _auth_customer(api_client, customer_user, role=role)
        forbidden_res = api_client.patch(
            url,
            {"status": OrderStatus.IN_PREPARATION},
            format="json",
        )
        assert forbidden_res.status_code == 403
        assert forbidden_res.data["code"] == "permission_denied"

    order.refresh_from_db()
    assert order.status == OrderStatus.PAYMENT_APPROVED


def test_hu41_dispatches_hu48_notification_signal_without_breaking_on_receiver_error(
    api_client, admin_user, customer_user, django_capture_on_commit_callbacks
):
    order = _create_order(
        user=customer_user,
        order_number="RM-20260610-0013",
        status=OrderStatus.PAYMENT_APPROVED,
    )
    _auth_admin(api_client, admin_user)

    captured_signals = []

    def _ok_receiver(sender, **kwargs):
        captured_signals.append(kwargs)

    def _failing_receiver(sender, **kwargs):
        raise RuntimeError("Notification provider timeout")

    order_status_changed.connect(_ok_receiver)
    order_status_changed.connect(_failing_receiver)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            response = api_client.patch(
                f"/api/v1/admin/orders/{order.order_number}/status/",
                {"status": OrderStatus.IN_PREPARATION, "note": "Disparar HU-48"},
                format="json",
            )
    finally:
        order_status_changed.disconnect(_ok_receiver)
        order_status_changed.disconnect(_failing_receiver)

    assert response.status_code == 200
    assert len(captured_signals) == 1
    assert captured_signals[0]["order"].id == order.id
    assert captured_signals[0]["from_status"] == OrderStatus.PAYMENT_APPROVED
    assert captured_signals[0]["to_status"] == OrderStatus.IN_PREPARATION
    assert captured_signals[0]["changed_by"] == admin_user

    order.refresh_from_db()
    assert order.status == OrderStatus.IN_PREPARATION
