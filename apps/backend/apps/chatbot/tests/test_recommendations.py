"""HU-52b: recomendaciones de prendas con stock según talla y color."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.chatbot import tools
from apps.chatbot.tests.conftest import AUTH, URL, call_turn, text_turn, tool_response


@pytest.fixture
def context():
    return tools.ToolContext()


@pytest.mark.django_db
def test_recommends_only_variants_with_stock_in_the_requested_size(catalog, context):
    """AC-HU-52b-1: solo variantes reales con stock (negro L agotado, gris M reservado)."""
    result = tools.recommend_products(context=context, query="algo para el frío", size="M")

    assert result["found"] is True
    assert [product["slug"] for product in result["products"]] == ["buzo-oversize-rm"]
    assert result["products"][0]["available_variants"] == [
        {"color": "Negro", "size": "M", "available_stock": 3}
    ]
    cards = context.collector.as_cards()
    assert [variant["id"] for variant in cards[0]["variants"]] == [catalog["negro_m"].id]


@pytest.mark.django_db
def test_use_synonyms_find_garments_without_naming_them(catalog, context):
    result = tools.recommend_products(context=context, query="para el calor")

    assert [product["slug"] for product in result["products"]] == ["camiseta-basica"]


@pytest.mark.django_db
def test_no_matches_suggests_the_catalog(catalog, context):
    """AC-HU-52b-2: sin coincidencias con stock, se informa y se sugiere el catálogo."""
    result = tools.recommend_products(context=context, query="buzo", size="S")

    assert result["found"] is False
    assert context.suggest_catalog is True
    assert context.collector.as_cards() == []


@pytest.mark.django_db
def test_vague_request_asks_for_details(catalog, context):
    """AC-HU-52b-3: una petición muy vaga pide aclarar o sugiere el catálogo."""
    result = tools.recommend_products(context=context, query="recomiéndame algo bonito")

    assert result["vague"] is True
    assert context.suggest_catalog is True


@pytest.mark.django_db
def test_api_returns_suggest_catalog_flag(api_client, verify_token, fake_gemini, catalog):
    fake_gemini.queue(
        call_turn("recommend_products", query="buzo", size="XS"),
        text_turn("No tengo prendas disponibles con esas características. Mira el catálogo."),
    )

    body = api_client.post(URL, {"message": "Buzo en XS"}, format="json", **AUTH).json()

    assert body["status"] == "ok"
    assert body["suggest_catalog"] is True
    assert body["products"] == []


@pytest.mark.django_db
def test_reply_with_invented_product_is_not_shown(api_client, verify_token, fake_gemini, catalog):
    """AC-HU-52b-4: un precio que no salió del catálogo delata un producto inventado."""
    fake_gemini.queue(
        call_turn("recommend_products", query="buzo", size="M"),
        text_turn("Te recomiendo la Chaqueta Polar RM por $ 89.000."),
    )

    body = api_client.post(URL, {"message": "Algo para el frío"}, format="json", **AUTH).json()

    assert body["status"] == "fallback"
    assert "Chaqueta Polar" not in body["reply"]
    assert body["products"] == []
    assert body["usage"]["used"] == 0


@pytest.mark.django_db
def test_reply_with_real_prices_is_shown(api_client, verify_token, fake_gemini, catalog):
    fake_gemini.queue(
        call_turn("recommend_products", query="buzo", size="M"),
        text_turn("Te recomiendo el Buzo Oversize RM negro M por $ 150.000; envío a Cali $ 5.000."),
    )

    body = api_client.post(URL, {"message": "Algo para el frío"}, format="json", **AUTH).json()

    assert body["status"] == "ok"
    assert body["products"][0]["slug"] == "buzo-oversize-rm"


@pytest.mark.django_db
def test_prices_without_any_tool_result_are_rejected(api_client, verify_token, fake_gemini):
    fake_gemini.queue(text_turn("Tenemos un jean a $ 120.000."))

    body = api_client.post(URL, {"message": "¿Tienen jeans?"}, format="json", **AUTH).json()

    assert body["status"] == "fallback"


@pytest.mark.django_db
def test_recommendation_does_not_read_purchase_history(
    api_client, verify_token, fake_gemini, catalog
):
    """AC-HU-52b-5: la recomendación no consulta pedidos del cliente."""
    fake_gemini.queue(
        call_turn("recommend_products", query="buzo", size="M"),
        text_turn("Te recomiendo el Buzo Oversize RM."),
    )

    with CaptureQueriesContext(connection) as queries:
        api_client.post(URL, {"message": "Recomiéndame un buzo M"}, format="json", **AUTH)

    sql = " ".join(query["sql"] for query in queries.captured_queries)
    assert "orders_" not in sql
    assert tool_response(fake_gemini, 1)["found"] is True
