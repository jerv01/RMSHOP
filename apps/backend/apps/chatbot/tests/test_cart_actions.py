"""HU-53 y HU-53b: agregar, modificar y quitar productos del carrito desde el chat."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.cart import services as cart_services
from apps.cart.models import CartItem, StockReservation
from apps.catalog.models import ProductVariant
from apps.chatbot.tests.conftest import (
    AUTH,
    URL,
    call_turn,
    put_in_cart,
    text_turn,
    tool_response,
)
from apps.core.exceptions import ApiError


def _items(user):
    return {(item.variant_id, item.quantity) for item in CartItem.objects.filter(cart__user=user)}


def _post(api_client, message):
    return api_client.post(URL, {"message": message}, format="json", **AUTH).json()


# --- HU-53: agregar ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_add_variant_with_stock(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-53-1: aparece en el carrito con reserva de 15 minutos y se confirma."""
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo", color="negro", size="M"),
        text_turn("Listo, agregué el Buzo Oversize RM negro M a tu carrito."),
    )

    body = _post(api_client, "Agrega el buzo negro M")

    assert tool_response(fake_gemini, 1)["added"] is True
    assert body["status"] == "ok"
    assert body["cart_updated"] is True
    assert body["actions"] == [
        {
            "type": "add",
            "product_name": "Buzo Oversize RM",
            "color": "Negro",
            "size": "M",
            "quantity": 1,
        }
    ]
    assert _items(customer) == {(catalog["negro_m"].id, 1)}
    reservation = StockReservation.objects.get(cart_item__cart__user=customer)
    remaining = reservation.expires_at - timezone.now()
    assert timedelta(minutes=14) < remaining <= timedelta(minutes=15)


@pytest.mark.django_db
def test_sold_out_variant_is_not_added(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-53-2: variante agotada: no se agrega y se informa."""
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo", color="negro", size="L"),
        text_turn("El buzo negro L está agotado."),
    )

    body = _post(api_client, "Agrega el buzo negro L")

    assert tool_response(fake_gemini, 1)["status"] == "agotada"
    assert body["cart_updated"] is False
    assert _items(customer) == set()


@pytest.mark.django_db
def test_more_than_available_is_not_added(api_client, verify_token, fake_gemini, catalog, customer):
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo", color="negro", size="M", quantity=5),
        text_turn("Solo quedan 3."),
    )

    _post(api_client, "Agrega 5 buzos negros M")

    assert tool_response(fake_gemini, 1)["max_additional"] == 3
    assert _items(customer) == set()


@pytest.mark.django_db
def test_ambiguous_request_asks_before_adding(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """AC-HU-53-3: sin talla ni color se pregunta lo que falta y no se agrega."""
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo"),
        text_turn("¿En qué color y talla lo quieres?"),
    )

    body = _post(api_client, "Agrega el buzo")

    result = tool_response(fake_gemini, 1)
    assert result["needs_clarification"] is True
    assert set(result["missing"]) == {"color", "talla"}
    assert body["actions"] == []
    assert _items(customer) == set()


@pytest.mark.django_db
@pytest.mark.parametrize("final_turn", ["", "FUERA_DE_CONTEXTO"])
def test_invalid_final_answer_leaves_cart_untouched(
    api_client, verify_token, fake_gemini, catalog, customer, final_turn
):
    """AC-HU-53-4: con respuesta vacía o fuera de contexto, el carrito no cambia."""
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo", color="negro", size="M"),
        text_turn(final_turn),
    )

    body = _post(api_client, "Agrega el buzo negro M")

    assert body["status"] in {"fallback", "out_of_scope"}
    assert body["cart_updated"] is False
    assert _items(customer) == set()


@pytest.mark.django_db
def test_failed_apply_reverts_and_informs(api_client, verify_token, fake_gemini, catalog, customer):
    """Si el stock se agota entre la validación y la aplicación, no cambia nada y se informa."""
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo", color="negro", size="M"),
        call_turn("add_to_cart", product="camiseta", color="blanco", size="S"),
        text_turn("Listo, agregué ambos."),
    )
    real_add = cart_services.add_to_cart

    def add_or_fail(**kwargs):
        if kwargs["variant_id"] == catalog["blanca_s"].id:
            raise ApiError("No hay disponibilidad suficiente para esta variante.", "out_of_stock")
        return real_add(**kwargs)

    with patch("apps.cart.services.add_to_cart", side_effect=add_or_fail):
        body = _post(api_client, "Agrega el buzo negro M y la camiseta blanca S")

    assert "Tu carrito no cambió" in body["reply"]
    assert body["cart_updated"] is False
    assert body["actions"] == []
    assert _items(customer) == set()


@pytest.mark.django_db
def test_only_the_session_cart_is_changed(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-53-5: solo cambia el carrito del cliente con sesión."""
    others_before = {
        (item.cart.user_id, item.variant_id, item.quantity)
        for item in CartItem.objects.exclude(cart__user=customer)
    }
    fake_gemini.queue(
        call_turn("add_to_cart", product="camiseta", color="blanco", size="S", user_id=999),
        text_turn("Agregada."),
    )

    _post(api_client, "Agrega la camiseta blanca S")

    assert _items(customer) == {(catalog["blanca_s"].id, 1)}
    others_after = {
        (item.cart.user_id, item.variant_id, item.quantity)
        for item in CartItem.objects.exclude(cart__user=customer)
    }
    assert others_after == others_before


@pytest.mark.django_db
def test_repeated_call_adds_only_what_was_asked(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """0 ítems no pedidos: dos llamadas para la misma variante cuentan una sola vez."""
    fake_gemini.queue(
        call_turn("add_to_cart", product="buzo", color="negro", size="M"),
        call_turn("add_to_cart", product="buzo", color="negro", size="M"),
        text_turn("Agregado."),
    )

    _post(api_client, "Agrega el buzo negro M")

    assert _items(customer) == {(catalog["negro_m"].id, 1)}


# --- HU-53b: modificar y quitar ----------------------------------------------------------------


@pytest.mark.django_db
def test_change_quantity(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-53b-1: se actualiza la cantidad y se confirma."""
    put_in_cart(customer, catalog["blanca_s"])
    fake_gemini.queue(
        call_turn("update_cart_item", product="camisetas", quantity=2),
        text_turn("Listo, ahora tienes 2 camisetas."),
    )

    body = _post(api_client, "Pon 2 camisetas")

    assert body["actions"][0]["type"] == "update"
    assert body["cart_updated"] is True
    assert _items(customer) == {(catalog["blanca_s"].id, 2)}


@pytest.mark.django_db
def test_quantity_above_stock_reports_the_maximum(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """AC-HU-53b-2: no se aplica y se informa el máximo."""
    put_in_cart(customer, catalog["blanca_s"])
    fake_gemini.queue(
        call_turn("update_cart_item", product="camiseta", quantity=9),
        text_turn("Solo hay 5 disponibles."),
    )

    body = _post(api_client, "Pon 9 camisetas")

    assert tool_response(fake_gemini, 1)["max_available"] == 5
    assert body["cart_updated"] is False
    assert _items(customer) == {(catalog["blanca_s"].id, 1)}


@pytest.mark.django_db
def test_ambiguous_item_asks_which(api_client, verify_token, fake_gemini, catalog, customer):
    """AC-HU-53b-3: con ítems similares, se pregunta cuál."""
    negra_m = ProductVariant.objects.create(
        product=catalog["camiseta"], color="Negro", size="M", stock_quantity=4
    )
    put_in_cart(customer, catalog["blanca_s"])
    put_in_cart(customer, negra_m)
    fake_gemini.queue(
        call_turn("remove_cart_item", product="camiseta"),
        text_turn("¿Cuál camiseta quieres quitar, la blanca S o la negra M?"),
    )

    body = _post(api_client, "Quita la camiseta")

    result = tool_response(fake_gemini, 1)
    assert result["needs_clarification"] is True
    assert len(result["options"]) == 2
    assert body["cart_updated"] is False
    assert len(_items(customer)) == 2


@pytest.mark.django_db
def test_remove_item_releases_its_reservation(
    api_client, verify_token, fake_gemini, catalog, customer
):
    put_in_cart(customer, catalog["negro_m"])
    put_in_cart(customer, catalog["blanca_s"])
    fake_gemini.queue(call_turn("remove_cart_item", product="buzo"), text_turn("Quité el buzo."))

    body = _post(api_client, "Quita el buzo")

    assert body["actions"][0]["type"] == "remove"
    assert _items(customer) == {(catalog["blanca_s"].id, 1)}
    assert not StockReservation.objects.filter(variant=catalog["negro_m"]).exists()


@pytest.mark.django_db
def test_failed_answer_does_not_change_quantities(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """AC-HU-53b-4: interpretación vacía: el carrito no cambia."""
    put_in_cart(customer, catalog["blanca_s"])
    fake_gemini.queue(call_turn("update_cart_item", product="camiseta", quantity=3), text_turn(""))

    body = _post(api_client, "Pon 3 camisetas")

    assert body["status"] == "fallback"
    assert _items(customer) == {(catalog["blanca_s"].id, 1)}


@pytest.mark.django_db
def test_cannot_touch_items_of_another_customer(
    api_client, verify_token, fake_gemini, catalog, customer
):
    """AC-HU-53b-5: el ítem gris M de otro cliente no se puede quitar desde este chat."""
    fake_gemini.queue(call_turn("remove_cart_item", product="buzo gris"), text_turn("No lo veo."))

    _post(api_client, "Quita el buzo gris")

    assert tool_response(fake_gemini, 1)["found"] is False
    assert CartItem.objects.filter(variant=catalog["gris_m"]).exists()
