import time
from decimal import Decimal
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from apps.cart.services import add_to_cart
from apps.catalog.models import Category, Product, ProductStatus, ProductVariant
from apps.inventory.models import StockMovement
from apps.orders.models import Order, OrderStatus, OrderStatusHistory
from apps.orders.services import (
    OrderNotCancellable,
    approve_order_payment,
    cancel_customer_order,
    change_order_status,
    create_order_from_cart,
)
from apps.payments.models import Payment, PaymentMethod, PaymentStatus
from apps.payments.services import apply_mp_order
from apps.shipping.models import ShippingZone
from apps.users.clerk import ClerkClaims, TokenVerificationFailed
from apps.users.models import User


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def shipping_zone(db) -> ShippingZone:
    zone, _ = ShippingZone.objects.update_or_create(
        municipality="Cali",
        defaults={"fee": Decimal("5000"), "is_active": True},
    )
    return zone


@pytest.fixture
def customer(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu32_customer_1",
        email="customer1.hu32@example.com",
        first_name="Valeria",
        last_name="Gomez",
    )


@pytest.fixture
def other_customer(db) -> User:
    return User.objects.create(
        clerk_user_id="user_hu32_customer_2",
        email="customer2.hu32@example.com",
        first_name="Camila",
        last_name="Rojas",
    )


@pytest.fixture
def variant(db) -> ProductVariant:
    category, _ = Category.objects.get_or_create(
        slug="anillos-hu32",
        defaults={"name": "Anillos HU32"},
    )
    product = Product.objects.create(
        name="Anillo Solitario HU32",
        slug="anillo-solitario-hu32",
        description="Prenda/accesorio de prueba para HU-32",
        category=category,
        price=Decimal("45000"),
        material="Acero inoxidable",
        status=ProductStatus.PUBLISHED,
    )
    return ProductVariant.objects.create(
        product=product,
        color="Plateado",
        size="M",
        stock_quantity=10,
    )


def _create_pending_order(*, user: User, variant: ProductVariant, quantity: int = 2) -> Order:
    add_to_cart(user=user, variant_id=variant.id, quantity=quantity)
    return create_order_from_cart(
        user=user,
        municipality="Cali",
        address_line="Calle 10 # 20-30 Apto 401",
        recipient_name="Valeria Gomez",
        phone="3001234567",
    )


def _claims_for(user: User, role: str | None = None) -> ClerkClaims:
    return ClerkClaims(sub=user.clerk_user_id, email=user.email, role=role)


@pytest.mark.django_db
class TestHU32CancelCustomerOrderAcceptance:
    """Pruebas de aceptación y RNF para HU-32: Cancelar pedido por el cliente."""

    def test_ac1_happy_path_cancels_pending_order_restores_stock_and_records_history(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=3)
        variant.refresh_from_db()
        assert variant.stock_quantity == 7

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(customer),
        ):
            detail_before = api_client.get(
                f"/api/v1/orders/{order.order_number}",
                HTTP_AUTHORIZATION="Bearer valid-token",
            )
            assert detail_before.status_code == 200
            assert detail_before.json()["status"] == OrderStatus.PENDING_PAYMENT
            assert detail_before.json()["can_cancel"] is True

            start = time.perf_counter()
            response = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel",
                data={"confirmed": True, "note": "Me equivoqué de talla"},
                format="json",
                HTTP_AUTHORIZATION="Bearer valid-token",
            )
            elapsed = time.perf_counter() - start

        assert response.status_code == 200
        assert elapsed < 3.0
        assert "no-store" in response.headers.get("Cache-Control", "")

        payload = response.json()
        assert payload["order_number"] == order.order_number
        assert payload["status"] == OrderStatus.CANCELLED
        assert payload["status_label"] == "Cancelado"
        assert payload["can_cancel"] is False
        assert any(
            entry["to_status"] == OrderStatus.CANCELLED for entry in payload["status_history"]
        )

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10

        refund_movements = StockMovement.objects.filter(
            variant=variant,
            reason=f"Devolución pedido {order.order_number}",
        )
        assert refund_movements.count() == 1
        assert refund_movements.first().delta == 3

        history = OrderStatusHistory.objects.filter(
            order=order,
            from_status=OrderStatus.PENDING_PAYMENT,
            to_status=OrderStatus.CANCELLED,
        ).first()
        assert history is not None
        assert history.changed_by_id == customer.id
        assert "Me equivoqué de talla" in history.note

        # Idempotencia del servicio si ya está cancelado: no duplica devolución de stock
        again = cancel_customer_order(user=customer, order_number=order.order_number)
        variant.refresh_from_db()
        assert again.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10
        assert (
            StockMovement.objects.filter(
                variant=variant,
                reason=f"Devolución pedido {order.order_number}",
            ).count()
            == 1
        )

    def test_ac1_allows_empty_payload_with_default_confirmation_and_trailing_slash(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=1)

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(customer),
        ):
            response = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel/",
                data={},
                format="json",
                HTTP_AUTHORIZATION="Bearer valid-token",
            )

        assert response.status_code == 200
        assert response.json()["status"] == OrderStatus.CANCELLED
        assert response.json()["can_cancel"] is False
        variant.refresh_from_db()
        assert variant.stock_quantity == 10

    def test_ac2_rejects_cancellation_when_payment_approved_or_later_states(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=2)
        approve_order_payment(order=order, note="Pago aprobado en pasarela")

        non_cancellable_transitions = [
            None,  # ya está en payment_approved
            OrderStatus.IN_PREPARATION,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
        ]

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(customer),
        ):
            for next_status in non_cancellable_transitions:
                if next_status is not None:
                    change_order_status(
                        order=order,
                        to_status=next_status,
                        changed_by=customer,
                        note=f"Avance a {next_status}",
                    )
                order.refresh_from_db()
                expected_status = order.status

                detail_resp = api_client.get(
                    f"/api/v1/orders/{order.order_number}",
                    HTTP_AUTHORIZATION="Bearer valid-token",
                )
                assert detail_resp.status_code == 200
                assert detail_resp.json()["can_cancel"] is False

                cancel_resp = api_client.post(
                    f"/api/v1/orders/{order.order_number}/cancel",
                    data={"confirmed": True},
                    format="json",
                    HTTP_AUTHORIZATION="Bearer valid-token",
                )
                assert cancel_resp.status_code == 409
                err = cancel_resp.json()
                assert err["code"] == "order_not_cancellable"
                assert "no puede cancelarse" in err["message"].lower()

                order.refresh_from_db()
                variant.refresh_from_db()
                assert order.status == expected_status
                assert variant.stock_quantity == 8

        with pytest.raises(OrderNotCancellable):
            cancel_customer_order(user=customer, order_number=order.order_number)

    def test_ac3_race_payment_approved_right_before_customer_cancel_returns_409(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=2)
        payment = Payment.objects.create(
            order=order,
            method=PaymentMethod.PSE,
            status=PaymentStatus.INITIATED,
            amount=order.total,
        )

        # El cliente abre la vista cuando aún estaba pendiente, pero el webhook
        # aprueba el pago un instante antes de que llegue el POST /cancel.
        apply_mp_order(
            payment=payment,
            mp_order={
                "id": "MP-ORD-RACE-1",
                "status": "processed",
                "status_detail": "accredited",
                "transactions": {
                    "payments": [
                        {
                            "id": "MP-PAY-RACE-1",
                            "status": "approved",
                            "status_detail": "accredited",
                        }
                    ]
                },
            },
        )

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(customer),
        ):
            response = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel",
                data={"confirmed": True},
                format="json",
                HTTP_AUTHORIZATION="Bearer valid-token",
            )

        assert response.status_code == 409
        body = response.json()
        assert body["code"] == "order_not_cancellable"

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.PAYMENT_APPROVED
        assert variant.stock_quantity == 8

    def test_ac3_race_customer_cancels_first_then_late_approved_webhook_does_not_reactivate(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=2)
        payment = Payment.objects.create(
            order=order,
            method=PaymentMethod.PSE,
            status=PaymentStatus.INITIATED,
            amount=order.total,
        )

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(customer),
        ):
            cancel_resp = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel",
                data={"confirmed": True},
                format="json",
                HTTP_AUTHORIZATION="Bearer valid-token",
            )
        assert cancel_resp.status_code == 200

        # Llega notificación tardía de pago aprobado después de la cancelación
        apply_mp_order(
            payment=payment,
            mp_order={
                "id": "MP-ORD-LATE-1",
                "status": "processed",
                "status_detail": "accredited",
                "transactions": {
                    "payments": [
                        {
                            "id": "MP-PAY-LATE-1",
                            "status": "approved",
                            "status_detail": "accredited",
                        }
                    ]
                },
            },
        )

        order.refresh_from_db()
        payment.refresh_from_db()
        variant.refresh_from_db()

        assert order.status == OrderStatus.CANCELLED
        assert variant.stock_quantity == 10
        assert payment.needs_review is True

    def test_rnf_confirmation_false_is_rejected_with_400_and_does_not_cancel(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=2)

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(customer),
        ):
            response = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel",
                data={"confirmed": False},
                format="json",
                HTTP_AUTHORIZATION="Bearer valid-token",
            )

        assert response.status_code == 400
        body = response.json()
        assert body["code"] == "validation_error"
        assert "confirmed" in body["fields"]

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.PENDING_PAYMENT
        assert variant.stock_quantity == 8

    def test_rnf_zero_data_leak_cannot_cancel_another_customers_order_or_missing_order(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        other_customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=2)

        with patch(
            "apps.users.authentication.verify_session_token",
            return_value=_claims_for(other_customer),
        ):
            other_resp = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel",
                data={"confirmed": True},
                format="json",
                HTTP_AUTHORIZATION="Bearer other-token",
            )
            missing_resp = api_client.post(
                "/api/v1/orders/RM-999999/cancel",
                data={"confirmed": True},
                format="json",
                HTTP_AUTHORIZATION="Bearer other-token",
            )

        assert other_resp.status_code == 404
        assert other_resp.json()["code"] == "not_found"
        assert missing_resp.status_code == 404
        assert missing_resp.json()["code"] == "not_found"

        with pytest.raises(Order.DoesNotExist):
            cancel_customer_order(user=other_customer, order_number=order.order_number)

        order.refresh_from_db()
        variant.refresh_from_db()
        assert order.status == OrderStatus.PENDING_PAYMENT
        assert variant.stock_quantity == 8

    def test_rnf_authentication_required_and_invalid_token_rejected(
        self,
        api_client: APIClient,
        shipping_zone: ShippingZone,
        customer: User,
        variant: ProductVariant,
    ):
        order = _create_pending_order(user=customer, variant=variant, quantity=1)

        unauth_resp = api_client.post(
            f"/api/v1/orders/{order.order_number}/cancel",
            data={"confirmed": True},
            format="json",
        )
        assert unauth_resp.status_code == 401
        assert unauth_resp.json()["code"] == "not_authenticated"

        with patch(
            "apps.users.authentication.verify_session_token",
            side_effect=TokenVerificationFailed("Token inválido"),
        ):
            bad_token_resp = api_client.post(
                f"/api/v1/orders/{order.order_number}/cancel",
                data={"confirmed": True},
                format="json",
                HTTP_AUTHORIZATION="Bearer invalid-token",
            )

        assert bad_token_resp.status_code == 401
        assert bad_token_resp.json()["code"] == "authentication_failed"

        order.refresh_from_db()
        assert order.status == OrderStatus.PENDING_PAYMENT
