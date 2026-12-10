"""HU-50 y HU-52: conversación y consultas de disponibilidad con datos reales."""

import json

import pytest

from apps.chatbot.tests.conftest import AUTH, URL, call_turn, text_turn


def _tool_response(fake_gemini, call_index: int) -> dict:
    """Respuesta de herramienta que el backend envió al modelo en la llamada `call_index`."""
    last = fake_gemini.calls[call_index]["contents"][-1]
    return last.parts[0].function_response.response


@pytest.mark.django_db
def test_customer_with_session_gets_reply(api_client, verify_token, fake_gemini):
    """AC-HU-50-1: con sesión, escribe y recibe respuesta."""
    fake_gemini.queue(text_turn("¡Hola! ¿Qué prenda de RM Shop buscas?"))

    response = api_client.post(URL, {"message": "Hola"}, format="json", **AUTH)

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "¡Hola! ¿Qué prenda de RM Shop buscas?"
    assert body["status"] == "ok"
    assert body["products"] == []
    assert body["usage"]["used"] == 1
    assert body["usage"]["remaining"] == 19


@pytest.mark.django_db
def test_variant_with_stock_is_confirmed_with_real_data(
    api_client, verify_token, fake_gemini, catalog
):
    """AC-HU-52-1: la variante con stock se confirma y se ofrece como tarjeta."""
    fake_gemini.queue(
        call_turn("get_availability", product="buzo", color="negro", size="M"),
        text_turn("Sí, el Buzo Oversize RM negro en talla M está disponible (3 unidades)."),
    )

    response = api_client.post(URL, {"message": "¿Hay buzo negro talla M?"}, format="json", **AUTH)

    assert response.status_code == 200
    tool_result = _tool_response(fake_gemini, 1)
    assert tool_result["found"] is True
    assert tool_result["products"][0]["variants"] == [
        {"color": "Negro", "size": "M", "available_stock": 3, "status": "disponible"}
    ]
    body = response.json()
    assert body["status"] == "ok"
    assert body["products"] == [
        {
            "slug": "buzo-oversize-rm",
            "name": "Buzo Oversize RM",
            "price": "150000",
            "image_url": None,
            "image_alt": "Buzo Oversize RM",
            "variants": [
                {
                    "id": catalog["negro_m"].id,
                    "color": "Negro",
                    "size": "M",
                    "available_stock": 3,
                }
            ],
        }
    ]


@pytest.mark.django_db
def test_sold_out_variant_is_reported_as_agotada(api_client, verify_token, fake_gemini, catalog):
    """AC-HU-52-2: la variante agotada se informa como agotada."""
    fake_gemini.queue(
        call_turn("get_availability", product="buzo", color="negro", size="L"),
        text_turn("El Buzo Oversize RM negro talla L está agotado."),
    )

    response = api_client.post(URL, {"message": "¿Buzo negro en L?"}, format="json", **AUTH)

    variants = _tool_response(fake_gemini, 1)["products"][0]["variants"]
    assert variants == [{"color": "Negro", "size": "L", "available_stock": 0, "status": "agotada"}]
    assert response.json()["products"][0]["variants"][0]["available_stock"] == 0


@pytest.mark.django_db
def test_reserved_stock_is_discounted(api_client, verify_token, fake_gemini, catalog):
    """0 discrepancias: las reservas vigentes se descuentan igual que en el catálogo."""
    fake_gemini.queue(
        call_turn("get_availability", product="buzo", color="gris", size="m"),
        text_turn("El buzo gris en M está agotado."),
    )

    api_client.post(URL, {"message": "¿Buzo gris M?"}, format="json", **AUTH)

    variants = _tool_response(fake_gemini, 1)["products"][0]["variants"]
    assert variants[0]["available_stock"] == 0
    assert variants[0]["status"] == "agotada"

    public = api_client.get("/api/v1/products/buzo-oversize-rm").json()
    gris = next(v for v in public["variants"] if v["color"] == "Gris")
    assert gris["available_quantity"] == variants[0]["available_stock"]


@pytest.mark.django_db
def test_unknown_product_is_not_invented(api_client, verify_token, fake_gemini, catalog):
    """AC-HU-52-3: un producto inexistente no se inventa y no aparece ninguna tarjeta."""
    fake_gemini.queue(
        call_turn("get_availability", product="zapatos de tacón"),
        text_turn("No encuentro ese producto en el catálogo de RM Shop."),
    )

    response = api_client.post(URL, {"message": "¿Tienen tacones?"}, format="json", **AUTH)

    assert _tool_response(fake_gemini, 1)["found"] is False
    assert response.json()["products"] == []


@pytest.mark.django_db
def test_search_products_never_returns_drafts(api_client, verify_token, fake_gemini, catalog):
    fake_gemini.queue(
        call_turn("search_products", query="chaqueta"),
        text_turn("No encuentro chaquetas en el catálogo."),
    )

    api_client.post(URL, {"message": "¿Tienen chaquetas?"}, format="json", **AUTH)

    assert "chaqueta-borrador" not in json.dumps(_tool_response(fake_gemini, 1))


@pytest.mark.django_db
def test_history_is_sent_to_the_model(api_client, verify_token, fake_gemini):
    history = [
        {"role": "user", "text": "¿Hay buzos?"},
        {"role": "model", "text": "Sí, tenemos el Buzo Oversize RM."},
    ]

    api_client.post(URL, {"message": "¿Y en negro?", "history": history}, format="json", **AUTH)

    contents = fake_gemini.calls[0]["contents"]
    assert [content.role for content in contents] == ["user", "model", "user"]
    assert contents[-1].parts[0].text == "¿Y en negro?"


@pytest.mark.django_db
def test_unknown_tool_is_not_executed(api_client, verify_token, fake_gemini):
    fake_gemini.queue(call_turn("add_to_cart", variant_id=1), text_turn("Listo."))

    api_client.post(URL, {"message": "Agrégalo"}, format="json", **AUTH)

    assert "no existe" in _tool_response(fake_gemini, 1)["error"]


@pytest.mark.django_db
def test_product_cards_fall_back_to_product_name_when_image_alt_is_blank(catalog):
    from apps.catalog.models import ProductImage
    from apps.chatbot.tools import ProductCollector, get_availability

    product = catalog["buzo"]
    ProductImage.objects.create(
        product=product, image="products/demo.webp", alt_text="", position=1
    )

    collector = ProductCollector()
    get_availability(collector=collector, product="buzo")
    cards = collector.as_cards()

    assert len(cards) == 1
    assert cards[0]["image_alt"] == product.name
