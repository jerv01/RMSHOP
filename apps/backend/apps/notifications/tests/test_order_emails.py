"""HU-46 a HU-49: correos transaccionales de los pedidos."""

import hashlib
import hmac
import smtplib
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.cart.services import add_to_cart
from apps.catalog.models import ProductVariant
from apps.notifications import services
from apps.notifications.models import NotificationLog
from apps.orders.models import OrderStatus
from apps.orders.services import approve_order_payment, change_order_status
from apps.payments.services import cancel_expired_orders
from apps.payments.tests.conftest import *  # noqa: F403 - clientes, variante, pedido y MercadoPago
from apps.payments.tests.conftest import DEBIT_PAYLOAD, mp_order
from apps.users.clerk import ClerkClaims
from apps.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

E = NotificationLog.Event
S = NotificationLog.Status
WEBHOOK_SECRET = "secreto-webhook"


@pytest.fixture(autouse=True)
def secrets(settings):
    settings.MERCADOPAGO_WEBHOOK_SECRET = WEBHOOK_SECRET
    settings.FRONTEND_BASE_URL = "https://tienda.test"


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """Ejecuta los envíos programados con `on_commit` al salir del bloque."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def admin_api():
    admin = UserFactory(email="admin@rmshop.test")
    client = APIClient()
    client.force_authenticate(
        user=admin, token=ClerkClaims(sub=admin.clerk_user_id, email=admin.email, role="admin")
    )
    return client


@pytest.fixture
def failing_send(monkeypatch):
    """Simula un fallo temporal del proveedor de correo hasta que se llame a `restore()`."""
    state = {"fail": True}
    original = services.EmailMultiAlternatives.send

    def send(self, *args, **kwargs):
        if state["fail"]:
            raise smtplib.SMTPServerDisconnected("Conexión perdida")
        return original(self, *args, **kwargs)

    monkeypatch.setattr("django.core.mail.EmailMultiAlternatives.send", send)
    return lambda: state.update(fail=False)


def _notify(data_id="ORD01TEST", request_id="req-1", ts="1700000000"):
    manifest = f"id:{data_id.lower()};request-id:{request_id};ts:{ts};"
    signature = hmac.new(WEBHOOK_SECRET.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return APIClient().post(
        f"/api/v1/webhooks/payments/mercadopago?data.id={data_id}&type=order",
        {"type": "order", "action": "order.processed", "data": {"id": data_id}},
        format="json",
        HTTP_X_SIGNATURE=f"ts={ts},v1={signature}",
        HTTP_X_REQUEST_ID=request_id,
    )


def _make_retry_due():
    NotificationLog.objects.update(last_attempt_at=timezone.now() - timedelta(minutes=2))


def _subjects():
    return [message.subject for message in mail.outbox]


@pytest.fixture
def paying_order(customer_api, pending_order, mp):
    mp.post("/v1/orders").respond(201, json=mp_order("processing", "in_process"))
    customer_api.post(f"/api/v1/orders/{pending_order.order_number}/payments", DEBIT_PAYLOAD)
    mail.outbox.clear()
    return pending_order


# HU-46: pedido creado ------------------------------------------------------------------------


def test_ac_hu_46_1_and_3_checkout_sends_summary_with_every_item(
    commit, customer, customer_api, cart_with_item, variant, checkout_data
):
    other = ProductVariant.objects.create(
        product=variant.product, color="Blanco", size="L", stock_quantity=3
    )
    add_to_cart(user=customer, variant_id=other.id, quantity=1)

    with commit():
        response = customer_api.post("/api/v1/checkout", checkout_data, format="json")

    assert response.status_code == 201
    number = response.json()["order_number"]
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == [customer.email]
    assert message.subject == f"Recibimos tu pedido {number}"
    body = message.body
    assert f"Pedido: {number}" in body
    assert "Estado: Pendiente de Pago" in body
    assert "Camiseta Pedido (Negro, talla M) x 2: $ 100.000" in body
    assert "Camiseta Pedido (Blanco, talla L) x 1: $ 50.000" in body
    assert "Envío a Cali: $ 5.000" in body
    assert "Total: $ 155.000" in body
    assert f"https://tienda.test/pedidos/{number}" in body
    html = message.alternatives[0][0]
    assert message.alternatives[0][1] == "text/html"
    assert "Blanco · Talla L" in html and "$ 155.000" in html


def test_ac_hu_46_failed_checkout_sends_nothing(commit, customer_api, checkout_data):
    with commit():
        response = customer_api.post("/api/v1/checkout", checkout_data, format="json")

    assert response.status_code == 400
    assert mail.outbox == []
    assert not NotificationLog.objects.exists()


def test_ac_hu_46_2_send_failure_keeps_order_and_is_retried(
    commit, customer_api, cart_with_item, checkout_data, failing_send
):
    with commit():
        response = customer_api.post("/api/v1/checkout", checkout_data, format="json")

    assert response.status_code == 201
    log = NotificationLog.objects.get(event=E.ORDER_CREATED)
    assert (log.status, log.attempts) == (S.FAILED, 1)
    assert mail.outbox == []

    failing_send()  # el proveedor vuelve a responder
    _make_retry_due()
    assert services.retry_failed_notifications() == 1

    log.refresh_from_db()
    assert log.status == S.SENT
    assert _subjects() == [f"Recibimos tu pedido {response.json()['order_number']}"]


# HU-47: resultado del pago -------------------------------------------------------------------


def test_ac_hu_47_1_and_3_repeated_approval_sends_one_email(commit, paying_order, mp):
    mp.get("/v1/orders/ORD01TEST").respond(200, json=mp_order("processed", "accredited"))

    with commit():
        _notify(request_id="req-1")
    with commit():
        _notify(request_id="req-2")

    assert _subjects() == [f"Pago aprobado: pedido {paying_order.order_number}"]
    body = mail.outbox[0].body
    assert "Estado: Pago aprobado" in body
    # Sin datos de pago ni de la tarjeta.
    for secret in ("tok_secreto", "client-token", "debvisa", "12345678"):
        assert secret not in body
        assert secret not in mail.outbox[0].alternatives[0][0]


def test_ac_hu_47_2_rejection_sends_a_single_rejection_and_cancellation_email(
    commit, paying_order, mp
):
    mp.get("/v1/orders/ORD01TEST").respond(200, json=mp_order("failed", "rejected_by_issuer"))

    with commit():
        _notify()

    paying_order.refresh_from_db()
    assert paying_order.status == OrderStatus.CANCELLED
    assert _subjects() == [f"Pago rechazado: pedido {paying_order.order_number} cancelado"]
    body = mail.outbox[0].body
    assert "fue rechazado, por eso el pedido fue cancelado" in body
    assert "Estado: Pago rechazado · Cancelado" in body
    # El cambio Pago rechazado -> Cancelado no genera un segundo correo (AC-HU-49-2).
    assert not NotificationLog.objects.filter(event=E.ORDER_CANCELLED).exists()


# HU-48: en preparación, enviado y entregado --------------------------------------------------


def _approve(order):
    approve_order_payment(order=order)
    mail.outbox.clear()


def test_ac_hu_48_1_and_3_admin_changes_send_one_email_each_in_order(
    commit, admin_api, pending_order
):
    _approve(pending_order)
    url = f"/api/v1/admin/orders/{pending_order.order_number}/status"

    with commit():
        first = admin_api.patch(url, {"status": OrderStatus.IN_PREPARATION}, format="json")
    with commit():
        second = admin_api.patch(url, {"status": OrderStatus.SHIPPED}, format="json")

    assert first.status_code == second.status_code == 200
    number = pending_order.order_number
    assert _subjects() == [
        f"Tu pedido {number} está en preparación",
        f"Tu pedido {number} fue enviado",
    ]
    assert f"Pedido: {number}" in mail.outbox[1].body
    assert "Estado: Enviado" in mail.outbox[1].body


def test_ac_hu_48_2_send_failure_keeps_status_and_is_retried(
    commit, admin_api, pending_order, failing_send
):
    _approve(pending_order)

    with commit():
        response = admin_api.patch(
            f"/api/v1/admin/orders/{pending_order.order_number}/status",
            {"status": OrderStatus.IN_PREPARATION},
            format="json",
        )

    assert response.status_code == 200
    pending_order.refresh_from_db()
    assert pending_order.status == OrderStatus.IN_PREPARATION
    assert NotificationLog.objects.get(event=E.IN_PREPARATION).status == S.FAILED

    failing_send()
    _make_retry_due()
    services.retry_failed_notifications()
    assert _subjects() == [f"Tu pedido {pending_order.order_number} está en preparación"]


def test_late_retry_shows_the_status_of_its_event_not_the_current_one(
    commit, pending_order, failing_send
):
    _approve(pending_order)
    with commit():
        change_order_status(order=pending_order, to_status=OrderStatus.IN_PREPARATION)
    failing_send()
    with commit():
        change_order_status(order=pending_order, to_status=OrderStatus.SHIPPED)

    _make_retry_due()
    services.retry_failed_notifications()

    preparation = next(m for m in mail.outbox if "preparación" in m.subject)
    assert "Estado: En preparación" in preparation.body


# HU-49: cualquier cambio de estado -----------------------------------------------------------


def test_ac_hu_49_3_timeout_cancellation_sends_cancellation_email(commit, pending_order, mp):
    pending_order.payment_expires_at = timezone.now() - timedelta(seconds=1)
    pending_order.save(update_fields=["payment_expires_at"])

    with commit():
        assert cancel_expired_orders() == 1

    assert _subjects() == [f"Tu pedido {pending_order.order_number} fue cancelado"]
    assert "no recibimos la confirmación del pago en 30 minutos" in mail.outbox[0].body
    assert "Estado: Cancelado" in mail.outbox[0].body


def test_customer_cancellation_sends_its_own_message(commit, customer_api, pending_order):
    with commit():
        response = customer_api.post(f"/api/v1/orders/{pending_order.order_number}/cancel")

    assert response.status_code == 200
    assert _subjects() == [f"Tu pedido {pending_order.order_number} fue cancelado"]
    assert "Cancelaste tu pedido" in mail.outbox[0].body


def test_ac_hu_49_1_and_2_each_change_sends_at_most_one_email(commit, customer, cart_with_item):
    from apps.orders.services import create_order_from_cart

    with commit():
        order = create_order_from_cart(
            user=customer,
            municipality="Cali",
            address_line="Calle 1",
            recipient_name="Ana",
            phone="3000000000",
        )
    for status in (
        OrderStatus.PAYMENT_APPROVED,
        OrderStatus.IN_PREPARATION,
        OrderStatus.SHIPPED,
        OrderStatus.DELIVERED,
    ):
        with commit():
            change_order_status(order=order, to_status=status)

    assert len(mail.outbox) == 5
    assert list(NotificationLog.objects.order_by("pk").values_list("event", flat=True)) == [
        E.ORDER_CREATED,
        E.PAYMENT_APPROVED,
        E.IN_PREPARATION,
        E.SHIPPED,
        E.DELIVERED,
    ]
    assert mail.outbox[-1].subject == f"Tu pedido {order.order_number} fue entregado"


def test_customer_without_email_is_skipped(commit, customer, pending_order):
    customer.email = ""
    customer.save(update_fields=["email"])

    with commit():
        approve_order_payment(order=pending_order)

    assert mail.outbox == []
    assert not NotificationLog.objects.filter(event=E.PAYMENT_APPROVED).exists()


def test_event_mapping():
    assert services.order_event_for(from_status="", to_status="pending_payment") == E.ORDER_CREATED
    assert services.order_event_for(from_status="payment_rejected", to_status="cancelled") is None
    assert (
        services.order_event_for(from_status="pending_payment", to_status="cancelled")
        == E.ORDER_CANCELLED
    )


def test_order_email_html_meets_wcag_semantics_font_size_and_contrast(
    commit, customer, pending_order
):
    with commit():
        approve_order_payment(order=pending_order)

    html = mail.outbox[0].alternatives[0][0]
    assert '<html lang="es">' in html
    assert '<meta charset="utf-8"' in html
    assert "font-size:16px" in html
    assert "#595959" in html
    assert "#767677" not in html
    assert '<th scope="col">' in html
    assert '<table width="100%" cellpadding="6"' in html
