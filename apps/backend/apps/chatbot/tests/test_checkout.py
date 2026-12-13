"""HU-54: dejar el carrito listo para pagar sin procesar pagos."""

import logging

import pytest
from django.utils import timezone

from apps.cart.models import StockReservation
from apps.chatbot import services
from apps.chatbot.tests.conftest import (
    AUTH,
    URL,
    call_turn,
    put_in_cart,
    text_turn,
    tool_response,
)

CARD = "4111 1111 1111 1111"


def _post(api_client, message, history=None):
    payload = {"message": message, "history": history or []}
    return api_client.post(URL, payload, format="json", **AUTH).json()


@pytest.mark.django_db
def test_cart_with_items_goes_to_checkout(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-54-1: con ítems, el chatbot lleva al checkout sin cobrar."""
    put_in_cart(customer, catalog["negro_m"])
    fake_gemini.queue(
        call_turn("prepare_checkout"),
        text_turn("Tu carrito está listo. Usa el botón Ir al pago para pagar en la pasarela."),
    )

    body = _post(api_client, "Quiero pagar")

    assert tool_response(fake_gemini, 1)["ready"] is True
    assert body["checkout_ready"] is True
    assert body["status"] == "ok"


@pytest.mark.django_db
def test_empty_cart_is_reported(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-54-2: carrito vacío: se informa que no hay productos."""
    fake_gemini.queue(call_turn("prepare_checkout"), text_turn("Tu carrito está vacío."))

    body = _post(api_client, "Quiero pagar")

    assert tool_response(fake_gemini, 1) == {
        "ready": False,
        "reason": "empty",
        "message": "El carrito no tiene productos: dilo e invita a agregar prendas.",
    }
    assert body["checkout_ready"] is False


@pytest.mark.django_db
def test_expired_reservation_is_checked_again_and_renewed(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """AC-HU-54-3: reserva vencida con stock: se avisa y se vuelve a reservar."""
    item = put_in_cart(customer, catalog["negro_m"], minutes=-5)
    fake_gemini.queue(
        call_turn("prepare_checkout"),
        text_turn("Tu reserva había vencido; la renové. Ya puedes ir al pago."),
    )

    body = _post(api_client, "Quiero pagar")

    assert tool_response(fake_gemini, 1)["renewed_after_expiration"][0]["product"] == (
        "Buzo Oversize RM"
    )
    assert body["checkout_ready"] is True
    assert body["actions"][0]["type"] == "re_reserve"
    assert StockReservation.objects.get(cart_item=item).expires_at > timezone.now()


@pytest.mark.django_db
def test_expired_reservation_without_stock_blocks_checkout(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """AC-HU-54-3: si al re-verificar ya no hay stock, se avisa y no se va al pago."""
    put_in_cart(customer, catalog["gris_m"], minutes=-5)  # La otra reserva vigente ocupa la unidad.
    fake_gemini.queue(
        call_turn("prepare_checkout"),
        text_turn("Tu reserva del buzo gris venció y ya no hay stock."),
    )

    body = _post(api_client, "Quiero pagar")

    result = tool_response(fake_gemini, 1)
    assert result["ready"] is False
    assert result["items"][0]["max_available"] == 0
    assert body["checkout_ready"] is False
    assert body["cart_updated"] is False


def test_no_payment_tool_is_offered_to_the_model():
    """AC-HU-54-4: no existe herramienta para cobrar; solo para preparar el checkout."""
    names = {
        declaration.name for declaration in services.TOOL_DECLARATIONS[0].function_declarations
    }
    assert "prepare_checkout" in names
    assert not any(word in name for name in names for word in ("pay", "charge", "card"))


def test_system_prompt_forbids_processing_payments():
    from apps.chatbot.prompts import SYSTEM_PROMPT

    assert "Nunca cobras" in SYSTEM_PROMPT
    assert "nunca pides datos de tarjeta" in SYSTEM_PROMPT


@pytest.mark.django_db
def test_card_data_is_blocked_without_calling_the_model(
    api_client, verify_token, fake_gemini, customer, caplog
):
    """AC-HU-54-5: no se usa ni almacena, y se recomienda no compartirla."""
    with caplog.at_level(logging.DEBUG, logger="apps.chatbot"):
        body = _post(api_client, f"Págame con esta tarjeta {CARD} cvv 123")

    assert body["status"] == "sensitive_data"
    assert "no compartas datos de tarjeta" in body["reply"]
    assert fake_gemini.calls == []
    assert body["usage"]["used"] == 0
    assert CARD not in caplog.text


@pytest.mark.django_db
def test_card_numbers_in_history_never_reach_the_model(api_client, verify_token, fake_gemini):
    history = [{"role": "user", "text": f"mi tarjeta es {CARD}"}, {"role": "model", "text": "Ok"}]

    _post(api_client, "¿Hay buzos?", history)

    sent = fake_gemini.sent_text()
    assert CARD not in sent
    assert "4111111111111111" not in sent
    assert "•••• 1111" in sent


def test_card_detection_ignores_numbers_that_are_not_cards():
    assert services.contains_card_number(CARD)
    assert services.contains_card_number("4111-1111-1111-1111")
    assert not services.contains_card_number("Pedido 1234567890123 de 2 buzos")
    assert not services.contains_card_number("Mi teléfono es 3001234567")
