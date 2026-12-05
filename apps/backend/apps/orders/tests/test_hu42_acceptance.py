"""Pruebas de aceptación para HU-42: Actualización automática de estados por eventos del sistema."""

import hashlib
import hmac
import logging
import time
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
import respx
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product, ProductVariant
from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from apps.orders.services import change_order_status
from apps.payments.models import Payment, PaymentMethod, PaymentStatus
from apps.payments.services import cancel_expired_orders
from apps.users.clerk import ClerkClaims
from apps.users.models import User

MP_BASE_URL = "https://api.mercadopago.test"
WEBHOOK_SECRET = "hu42-test-webhook-secret"
CRON_SECRET = "hu42-test-cron-secret"


def build_mp_order(
    order_id: str = "ORD01HU42",
    status: str = "processed",
    status_detail: str = "accredited",
    payment_id: str | None = None,
    payment_status: str | None = None,
) -> dict:
    resolved_payment_status = (
        payment_status
        if payment_status is not None
        else ("approved" if status == "processed" else "rejected")
    )
    return {
        "id": order_id,
        "status": status,
        "status_detail": status_detail,
        "transactions": {
            "payments": [
                {
                    "id": payment_id or f"PAY-{order_id}",
                    "status": resolved_payment_status,
                    "status_detail": status_detail,
                }
            ]
        },
    }


def build_mp_signature(
    data_id: str,
    request_id: str = "req-hu42-1",
    ts: int | None = None,
    secret: str = WEBHOOK_SECRET,
) -> str:
    timestamp = ts if ts is not None else int(time.time())
    manifest = f"id:{data_id.lower()};request-id:{request_id};ts:{timestamp};"
    digest = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"ts={timestamp},v1={digest}"


def post_mp_webhook(
    client: APIClient,
    mp_order_id: str,
    request_id: str = "req-hu42-1",
):
    sig = build_mp_signature(data_id=mp_order_id, request_id=request_id)
    url = f"/api/v1/webhooks/payments/mercadopago?data.id={mp_order_id}&type=order"
    return client.post(
        url,
        data={"type": "order", "action": "order.processed", "data": {"id": mp_order_id}},
        format="json",
        HTTP_X_SIGNATURE=sig,
        HTTP_X_REQUEST_ID=request_id,
    )


@pytest.fixture
def mp_env(settings):
    settings.MERCADOPAGO_ACCESS_TOKEN = "TEST-HU42-TOKEN"
    settings.MERCADOPAGO_API_BASE_URL = MP_BASE_URL
    settings.MERCADOPAGO_TIMEOUT_SECONDS = 1
    settings.MERCADOPAGO_WEBHOOK_SECRET = WEBHOOK_SECRET
    settings.CRON_SECRET = CRON_SECRET
    with respx.mock(base_url=MP_BASE_URL, assert_all_called=False) as router:
        yield router


@pytest.fixture
def customer_user(db):
    return User.objects.create(
        clerk_user_id="user_hu42_customer",
        email="cliente.hu42@rmshop.test",
        first_name="Valeria",
        last_name="Gómez",
    )


@pytest.fixture
def admin_user(db):
    return User.objects.create(
        clerk_user_id="user_hu42_admin",
        email="admin.hu42@rmshop.test",
        first_name="Carlos",
        last_name="Admin",
    )


@pytest.fixture
def admin_client(admin_user):
    client = APIClient()
    client.force_authenticate(
        user=admin_user,
        token=ClerkClaims(
            sub=admin_user.clerk_user_id,
            email=admin_user.email,
            role="admin",
        ),
    )
    return client


@pytest.fixture
def customer_client(customer_user):
    client = APIClient()
    client.force_authenticate(
        user=customer_user,
        token=ClerkClaims(
            sub=customer_user.clerk_user_id,
            email=customer_user.email,
            role=None,
        ),
    )
    return client


@pytest.fixture
def variant(db):
    category = Category.objects.create(name="Camisetas HU42", slug="camisetas-hu42")
    product = Product.objects.create(
        category=category,
        name="Camiseta Oversize HU42",
        slug="camiseta-oversize-hu42",
        description="Camiseta para pruebas de actualización automática HU-42",
        price=Decimal("70000"),
        material="Algodón",
    )
    return ProductVariant.objects.create(
        product=product,
        color="Negro",
        size="M",
        stock_quantity=10,
    )


def create_pending_order_with_payment(
    user: User,
    variant: ProductVariant,
    order_number: str = "RM-HU42-0001",
    mp_order_id: str = "ORD01HU42",
    quantity: int = 3,
    expires_delta: timedelta = timedelta(minutes=30),
) -> tuple[Order, Payment]:
    """Crea un pedido en PENDING_PAYMENT con stock descontado, historial inicial y pago."""
    variant.stock_quantity -= quantity
    variant.save(update_fields=["stock_quantity"])

    subtotal = variant.product.price * quantity
    shipping_cost = Decimal("10000")
    total = subtotal + shipping_cost

    order = Order.objects.create(
        user=user,
        order_number=order_number,
        status=OrderStatus.PENDING_PAYMENT,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=total,
        municipality="Cali",
        address_line="Calle 10 # 43A-20",
        recipient_name="Valeria Gómez",
        phone="3001234567",
        payment_expires_at=timezone.now() + expires_delta,
    )
    OrderItem.objects.create(
        order=order,
        variant=variant,
        product_name=variant.product.name,
        color=variant.color,
        size=variant.size,
        unit_price=variant.product.price,
        quantity=quantity,
        subtotal=subtotal,
    )
    OrderStatusHistory.objects.create(
        order=order,
        from_status="",
        to_status=OrderStatus.PENDING_PAYMENT,
        changed_by=None,
        note="Pedido creado.",
    )
    payment = Payment.objects.create(
        order=order,
        method=PaymentMethod.DEBIT_CARD,
        status=PaymentStatus.PROCESSING,
        amount=total,
        mp_order_id=mp_order_id,
        mp_payment_id=f"PAY-{mp_order_id}",
    )
    return order, payment


@pytest.mark.django_db
class TestHU42HappyPathAndAutomaticEvents:
    """
    AC-HU-42-1 y validación de los 4 eventos automáticos del sistema (HU-22, HU-23, HU-24, HU-32)
    con reflejo inmediato en el panel administrativo sin intervención manual.
    """

    def test_ac1_approved_payment_updates_order_automatically_and_reflects_in_admin_panel(
        self,
        mp_env,
        customer_user,
        variant,
        admin_client,
    ):
        """
        AC-HU-42-1: Dado un pedido en PENDING_PAYMENT, cuando llega el evento de pago
        aprobado en MercadoPago, cambia automáticamente a PAYMENT_APPROVED en < 30s y
        el administrador lo ve en lista y detalle con origen 'Sistema'.
        """
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-AC1",
            mp_order_id="ORD01AC1",
        )
        mp_env.get("/v1/orders/ORD01AC1").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01AC1",
                    status="processed",
                    status_detail="accredited",
                ),
            )
        )

        webhook_client = APIClient()
        start_time = time.monotonic()
        response = post_mp_webhook(webhook_client, mp_order_id="ORD01AC1")
        elapsed_seconds = time.monotonic() - start_time

        assert response.status_code == 200
        assert elapsed_seconds < 30.0

        order.refresh_from_db()
        payment.refresh_from_db()
        assert order.status == OrderStatus.PAYMENT_APPROVED
        assert payment.status == PaymentStatus.APPROVED
        assert payment.needs_review is False

        transitions = list(
            OrderStatusHistory.objects.filter(order=order).order_by("created_at", "id")
        )
        assert len(transitions) == 2
        approval_transition = transitions[-1]
        assert approval_transition.from_status == OrderStatus.PENDING_PAYMENT
        assert approval_transition.to_status == OrderStatus.PAYMENT_APPROVED
        assert approval_transition.changed_by_id is None

        list_resp = admin_client.get("/api/v1/admin/orders/")
        assert list_resp.status_code == 200
        results = list_resp.data["results"] if "results" in list_resp.data else list_resp.data
        order_row = next(item for item in results if item["order_number"] == order.order_number)
        assert order_row["status"] == OrderStatus.PAYMENT_APPROVED
        assert order_row["status_label"] == "Pago aprobado"

        detail_resp = admin_client.get(f"/api/v1/admin/orders/{order.order_number}/")
        assert detail_resp.status_code == 200
        assert detail_resp.data["status"] == OrderStatus.PAYMENT_APPROVED
        assert detail_resp.data["status_label"] == "Pago aprobado"

        history_payload = detail_resp.data["status_history"]
        approved_entry = next(
            h for h in history_payload if h["to_status"] == OrderStatus.PAYMENT_APPROVED
        )
        assert approved_entry["from_status"] == OrderStatus.PENDING_PAYMENT
        assert approved_entry["is_automatic"] is True
        assert approved_entry["origin"] == "Sistema"

    def test_rejected_payment_webhook_transitions_to_cancelled_restores_stock_and_shows_in_admin(
        self,
        mp_env,
        customer_user,
        variant,
        admin_client,
    ):
        """
        Evento HU-23: Cuando el webhook reporta pago rechazado ('failed'), pasa a
        PAYMENT_REJECTED -> CANCELLED, reintegra el stock y se ve en admin como 'Sistema'.
        """
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-REJECT",
            mp_order_id="ORD01REJECT",
            quantity=3,
        )
        assert variant.stock_quantity == 7

        mp_env.get("/v1/orders/ORD01REJECT").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01REJECT",
                    status="failed",
                    status_detail="cc_rejected_bad_filled_security_code",
                ),
            )
        )

        response = post_mp_webhook(APIClient(), mp_order_id="ORD01REJECT")
        assert response.status_code == 200

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.CANCELLED
        assert payment.status == PaymentStatus.REJECTED
        assert variant.stock_quantity == 10

        detail_resp = admin_client.get(f"/api/v1/admin/orders/{order.order_number}/")
        assert detail_resp.status_code == 200
        assert detail_resp.data["status"] == OrderStatus.CANCELLED
        assert detail_resp.data["status_label"] == "Cancelado"

        history_payload = detail_resp.data["status_history"]
        to_statuses = [h["to_status"] for h in history_payload]
        assert OrderStatus.PAYMENT_REJECTED in to_statuses
        assert OrderStatus.CANCELLED in to_statuses
        for entry in history_payload:
            assert entry["is_automatic"] is True
            assert entry["origin"] == "Sistema"

    def test_expired_order_scheduled_event_cancels_order_restores_stock_and_shows_in_admin(
        self,
        mp_env,
        customer_user,
        variant,
        admin_client,
    ):
        """
        Evento HU-24: Al vencer la ventana de 30 minutos y ejecutarse las tareas programadas,
        el pedido pasa automáticamente a CANCELLED, devuelve stock y marca origen 'Sistema'.
        """
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-EXPIRED",
            mp_order_id="ORD01EXPIRED",
            quantity=2,
            expires_delta=timedelta(minutes=-31),
        )
        assert variant.stock_quantity == 8

        mp_env.get("/v1/orders/ORD01EXPIRED").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01EXPIRED",
                    status="processing",
                    status_detail="in_process",
                    payment_status="in_process",
                ),
            )
        )

        resp = APIClient().post(
            "/api/v1/internal/run-scheduled-tasks",
            HTTP_X_CRON_SECRET=CRON_SECRET,
        )
        assert resp.status_code == 200
        assert resp.json()["cancelled_orders"] == 1

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.CANCELLED
        assert payment.status == PaymentStatus.PROCESSING
        assert variant.stock_quantity == 10

        detail_resp = admin_client.get(f"/api/v1/admin/orders/{order.order_number}/")
        assert detail_resp.status_code == 200
        assert detail_resp.data["status"] == OrderStatus.CANCELLED
        cancelled_entry = next(
            h for h in detail_resp.data["status_history"] if h["to_status"] == OrderStatus.CANCELLED
        )
        assert cancelled_entry["from_status"] == OrderStatus.PENDING_PAYMENT
        assert cancelled_entry["is_automatic"] is True
        assert cancelled_entry["origin"] == "Sistema"

    def test_customer_cancellation_updates_status_automatically_for_admin_panel(
        self,
        customer_user,
        customer_client,
        variant,
        admin_client,
    ):
        """
        Evento HU-32: Al cancelar el cliente antes del pago, el estado pasa a CANCELLED
        sin intervención del administrador y el detalle refleja origen 'Cliente'.
        """
        order, _ = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-CUSTCANCEL",
            mp_order_id="ORD01CUSTCANCEL",
            quantity=4,
        )
        assert variant.stock_quantity == 6

        cancel_resp = customer_client.post(
            f"/api/v1/orders/{order.order_number}/cancel/",
            data={"confirmed": True},
            format="json",
        )
        assert cancel_resp.status_code == 200

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10

        detail_resp = admin_client.get(f"/api/v1/admin/orders/{order.order_number}/")
        assert detail_resp.status_code == 200
        assert detail_resp.data["status"] == OrderStatus.CANCELLED
        cancelled_entry = next(
            h for h in detail_resp.data["status_history"] if h["to_status"] == OrderStatus.CANCELLED
        )
        assert cancelled_entry["from_status"] == OrderStatus.PENDING_PAYMENT
        assert cancelled_entry["origin"] == "Cliente"


@pytest.mark.django_db
class TestHU42DuplicateEventsIdempotency:
    """
    AC-HU-42-2 (Alternativo/Error - Evento duplicado):
    Evita duplicar cambios en el historial o movimientos de stock y mantiene el estado.
    """

    def test_ac2_duplicate_approved_webhook_does_not_duplicate_history_or_change_status(
        self,
        mp_env,
        customer_user,
        variant,
        admin_user,
    ):
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-DUP-APP",
            mp_order_id="ORD01DUPAPP",
            quantity=2,
        )
        mp_env.get("/v1/orders/ORD01DUPAPP").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01DUPAPP",
                    status="processed",
                    status_detail="accredited",
                ),
            )
        )

        webhook_client = APIClient()
        first_resp = post_mp_webhook(
            webhook_client,
            mp_order_id="ORD01DUPAPP",
            request_id="req-dup-1",
        )
        second_resp = post_mp_webhook(
            webhook_client,
            mp_order_id="ORD01DUPAPP",
            request_id="req-dup-2",
        )
        assert first_resp.status_code == 200
        assert second_resp.status_code == 200

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.PAYMENT_APPROVED
        assert payment.status == PaymentStatus.APPROVED
        assert payment.needs_review is False
        assert variant.stock_quantity == 8

        approved_transitions = OrderStatusHistory.objects.filter(
            order=order,
            to_status=OrderStatus.PAYMENT_APPROVED,
        )
        assert approved_transitions.count() == 1

        # Si el admin ya avanzó el pedido a IN_PREPARATION y llega un webhook duplicado
        change_order_status(
            order=order,
            to_status=OrderStatus.IN_PREPARATION,
            changed_by=admin_user,
            note="Preparando paquete",
        )
        third_resp = post_mp_webhook(
            webhook_client,
            mp_order_id="ORD01DUPAPP",
            request_id="req-dup-3",
        )
        assert third_resp.status_code == 200

        order.refresh_from_db()
        payment.refresh_from_db()
        assert order.status == OrderStatus.IN_PREPARATION
        assert payment.needs_review is False
        assert OrderStatusHistory.objects.filter(order=order).count() == 3

    def test_ac2_duplicate_rejected_webhook_does_not_restore_stock_twice_or_duplicate_history(
        self,
        mp_env,
        customer_user,
        variant,
    ):
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-DUP-REJ",
            mp_order_id="ORD01DUPREJ",
            quantity=3,
        )
        assert variant.stock_quantity == 7

        mp_env.get("/v1/orders/ORD01DUPREJ").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01DUPREJ",
                    status="failed",
                    status_detail="cc_rejected_other_reason",
                ),
            )
        )

        webhook_client = APIClient()
        resp1 = post_mp_webhook(webhook_client, mp_order_id="ORD01DUPREJ", request_id="req-rej-1")
        resp2 = post_mp_webhook(webhook_client, mp_order_id="ORD01DUPREJ", request_id="req-rej-2")
        assert resp1.status_code == 200
        assert resp2.status_code == 200

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.CANCELLED
        assert payment.status == PaymentStatus.REJECTED
        assert payment.needs_review is False
        assert variant.stock_quantity == 10
        assert OrderStatusHistory.objects.filter(order=order).count() == 3

    def test_ac2_duplicate_expiration_run_is_idempotent(
        self,
        mp_env,
        customer_user,
        variant,
    ):
        order, _ = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-DUP-EXP",
            mp_order_id="ORD01DUPEXP",
            quantity=3,
            expires_delta=timedelta(minutes=-35),
        )
        assert variant.stock_quantity == 7

        mp_env.get("/v1/orders/ORD01DUPEXP").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01DUPEXP",
                    status="processing",
                    status_detail="in_process",
                    payment_status="in_process",
                ),
            )
        )

        first_count = cancel_expired_orders()
        second_count = cancel_expired_orders()

        assert first_count == 1
        assert second_count == 0

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10
        assert OrderStatusHistory.objects.filter(order=order).count() == 2


@pytest.mark.django_db
class TestHU42ContradictoryEvents:
    """
    AC-HU-42-3 (Caso límite - Evento contradictorio):
    No aplica transiciones incompatibles y registra alerta (needs_review + WARNING).
    """

    def test_ac3_late_approval_on_already_cancelled_order_keeps_cancelled_and_flags_review(
        self,
        mp_env,
        customer_user,
        variant,
        caplog,
    ):
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-LATE-APP",
            mp_order_id="ORD01LATEAPP",
            quantity=2,
            expires_delta=timedelta(minutes=-40),
        )
        mp_env.get("/v1/orders/ORD01LATEAPP").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01LATEAPP",
                    status="processing",
                    status_detail="in_process",
                    payment_status="in_process",
                ),
            )
        )
        assert cancel_expired_orders() == 1

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10
        history_count_before = OrderStatusHistory.objects.filter(order=order).count()

        mp_env.get("/v1/orders/ORD01LATEAPP").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01LATEAPP",
                    status="processed",
                    status_detail="accredited",
                ),
            )
        )

        with caplog.at_level(logging.WARNING, logger="apps.payments.services"):
            resp = post_mp_webhook(
                APIClient(),
                mp_order_id="ORD01LATEAPP",
                request_id="req-contradictory-app",
            )

        assert resp.status_code == 200

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10
        assert OrderStatusHistory.objects.filter(order=order).count() == history_count_before
        assert payment.needs_review is True
        assert payment.status == PaymentStatus.APPROVED
        assert any("revisión manual" in record.message.lower() for record in caplog.records)

    def test_ac3_contradictory_rejection_on_approved_in_preparation_order_keeps_state_and_flags(
        self,
        mp_env,
        customer_user,
        variant,
        admin_user,
        caplog,
    ):
        order, payment = create_pending_order_with_payment(
            user=customer_user,
            variant=variant,
            order_number="RM-HU42-CONTRA-REJ",
            mp_order_id="ORD01CONTRAREJ",
            quantity=3,
        )
        mp_env.get("/v1/orders/ORD01CONTRAREJ").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01CONTRAREJ",
                    status="processed",
                    status_detail="accredited",
                ),
            )
        )
        webhook_client = APIClient()
        resp_ok = post_mp_webhook(
            webhook_client,
            mp_order_id="ORD01CONTRAREJ",
            request_id="req-ok-first",
        )
        assert resp_ok.status_code == 200

        order.refresh_from_db()
        change_order_status(
            order=order,
            to_status=OrderStatus.IN_PREPARATION,
            changed_by=admin_user,
            note="En alistamiento",
        )
        history_count_before = OrderStatusHistory.objects.filter(order=order).count()

        mp_env.get("/v1/orders/ORD01CONTRAREJ").mock(
            return_value=httpx.Response(
                200,
                json=build_mp_order(
                    order_id="ORD01CONTRAREJ",
                    status="failed",
                    status_detail="cc_rejected_other_reason",
                ),
            )
        )

        with caplog.at_level(logging.WARNING, logger="apps.payments.services"):
            resp_contra = post_mp_webhook(
                webhook_client,
                mp_order_id="ORD01CONTRAREJ",
                request_id="req-contra-rej",
            )

        assert resp_contra.status_code == 200

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.IN_PREPARATION
        assert payment.status == PaymentStatus.APPROVED
        assert payment.needs_review is True
        assert variant.stock_quantity == 7
        assert OrderStatusHistory.objects.filter(order=order).count() == history_count_before
        assert any("contradictorio" in record.message.lower() for record in caplog.records)
