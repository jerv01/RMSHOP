import pytest

from apps.chatbot import tools


@pytest.fixture
def collector():
    return tools.ProductCollector()


@pytest.mark.django_db
def test_search_ignores_accents_case_and_plurals(catalog, collector):
    result = tools.search_products(collector=collector, query="CAMISETAS basica algodon")

    assert result["found"] is True
    assert result["products"][0]["slug"] == "camiseta-basica"


@pytest.mark.django_db
def test_search_by_category(catalog, collector):
    result = tools.search_products(collector=collector, query="", category="Buzos")

    assert [product["slug"] for product in result["products"]] == ["buzo-oversize-rm"]


@pytest.mark.django_db
def test_search_without_matches(catalog, collector):
    result = tools.search_products(collector=collector, query="zapatos")

    assert result["found"] is False
    assert collector.as_cards() == []


@pytest.mark.django_db
def test_availability_lists_offered_options_when_variant_does_not_exist(catalog, collector):
    result = tools.get_availability(collector=collector, product="buzo", color="rojo", size="XL")

    product = result["products"][0]
    assert product["requested_variant_exists"] is False
    assert product["variants"] == []
    assert product["colors_offered"] == ["Gris", "Negro"]
    assert product["sizes_offered"] == ["L", "M"]


@pytest.mark.django_db
def test_availability_ignores_accents_in_color(catalog, collector):
    result = tools.get_availability(collector=collector, product="camiseta", color="blancó")

    assert result["products"][0]["variants"][0]["available_stock"] == 5


@pytest.mark.django_db
def test_tool_arguments_are_whitelisted(catalog, collector):
    result = tools.execute(
        "search_products", {"query": "buzo", "user_email": "x@example.com"}, collector=collector
    )

    assert result["found"] is True


@pytest.mark.django_db
def test_specific_availability_replaces_general_search_card(catalog, collector):
    tools.search_products(collector=collector, query="buzo")
    tools.get_availability(collector=collector, product="buzo", color="negro", size="M")

    cards = collector.as_cards()
    assert len(cards) == 1
    assert [variant["size"] for variant in cards[0]["variants"]] == ["M"]


@pytest.mark.django_db
@pytest.mark.parametrize("color", ["negra", "NEGROS", "Negro"])
def test_availability_color_ignores_gender_and_plural(catalog, collector, color):
    result = tools.get_availability(collector=collector, product="buzo", color=color, size="M")

    assert result["products"][0]["variants"][0]["color"] == "Negro"


@pytest.mark.django_db
def test_availability_drops_products_without_the_requested_variant(catalog, collector):
    """Al preguntar por una camiseta blanca no aparece el buzo, aunque ambos sean de algodón."""
    result = tools.get_availability(collector=collector, product="algodon", color="blanca")

    assert [product["slug"] for product in result["products"]] == ["camiseta-basica"]
    assert [card["slug"] for card in collector.as_cards()] == ["camiseta-basica"]
