"""Pruebas de aceptación HU-6 (visualización de oferta) y HU-7 (gestión de `on_sale`)."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from rest_framework import status

from apps.catalog.models import Category, Product, ProductStatus, ProductVariant
from apps.catalog.services import OFFER_PRICE_ERROR, create_product, update_product
from apps.users.clerk import ClerkClaims
from apps.users.models import User

ADMIN_URL = "/api/v1/admin/products"


@pytest.fixture
def admin_client(api_client):
    user = User.objects.create(clerk_user_id="admin_hu7", email="admin-hu7@rmshop.co")
    claims = ClerkClaims(sub="admin_hu7", email="admin-hu7@rmshop.co", role="admin")
    api_client.force_authenticate(user=user, token=claims)
    return api_client


@pytest.fixture
def category():
    return Category.objects.get(slug="camisetas-tops")


def _product(category, *, price="75000", previous_price=None, on_sale=False, published=False):
    product = Product.objects.create(
        name="Camiseta Oferta",
        slug=f"camiseta-oferta-{Product.objects.count() + 1}",
        description="Camiseta de prueba.",
        price=Decimal(price),
        previous_price=Decimal(previous_price) if previous_price is not None else None,
        on_sale=on_sale,
        material="Algodón",
        category=category,
        status=ProductStatus.PUBLISHED if published else ProductStatus.DRAFT,
    )
    if published:
        ProductVariant.objects.create(product=product, color="Negro", size="M", stock_quantity=3)
    return product


# ---------------------------------------------------------------------------
# Modelo y servicios
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_create_product_defaults_on_sale_to_false(category):
    product, _ = create_product(
        name="Camiseta Nueva",
        description="Descripción",
        price=Decimal("75000"),
        previous_price=Decimal("90000"),
        material="Algodón",
        category=category,
    )
    assert product.on_sale is False
    assert product.has_active_offer is False


@pytest.mark.django_db
@pytest.mark.parametrize("previous_price", [None, "", "75000", "60000"])
def test_create_product_with_on_sale_requires_previous_price_greater_than_price(
    category, previous_price
):
    with pytest.raises(ValidationError) as exc:
        create_product(
            name="Camiseta Inválida",
            description="Descripción",
            price=Decimal("75000"),
            previous_price=previous_price,
            material="Algodón",
            category=category,
            on_sale=True,
        )
    assert exc.value.message_dict["previous_price"] == [OFFER_PRICE_ERROR]
    assert not Product.objects.filter(name="Camiseta Inválida").exists()


@pytest.mark.django_db
def test_create_product_with_valid_offer(category):
    product, _ = create_product(
        name="Camiseta En Oferta",
        description="Descripción",
        price=Decimal("75000"),
        previous_price=Decimal("90000"),
        material="Algodón",
        category=category,
        on_sale=True,
    )
    assert product.on_sale is True
    assert product.has_active_offer is True


@pytest.mark.django_db
def test_update_product_deactivating_offer_keeps_previous_price(category):
    product = _product(category, previous_price="90000", on_sale=True)

    updated = update_product(product_id=product.id, on_sale=False)

    assert updated.on_sale is False
    assert updated.previous_price == Decimal("90000")


@pytest.mark.django_db
def test_update_product_previous_price_none_clears_and_omitted_keeps(category):
    product = _product(category, previous_price="90000")

    kept = update_product(product_id=product.id, name="Camiseta Renombrada")
    assert kept.previous_price == Decimal("90000")

    cleared = update_product(product_id=product.id, previous_price=None)
    assert cleared.previous_price is None


@pytest.mark.django_db
def test_update_product_cannot_clear_previous_price_while_on_sale(category):
    product = _product(category, previous_price="90000", on_sale=True)

    with pytest.raises(ValidationError) as exc:
        update_product(product_id=product.id, previous_price=None)

    assert exc.value.message_dict["previous_price"] == [OFFER_PRICE_ERROR]
    product.refresh_from_db()
    assert product.previous_price == Decimal("90000")


@pytest.mark.django_db
def test_update_product_rejects_price_change_that_breaks_active_offer(category):
    product = _product(category, previous_price="90000", on_sale=True)

    with pytest.raises(ValidationError) as exc:
        update_product(product_id=product.id, price=Decimal("95000"))

    assert exc.value.message_dict["previous_price"] == [OFFER_PRICE_ERROR]
    product.refresh_from_db()
    assert product.price == Decimal("75000")


@pytest.mark.django_db
def test_update_product_allows_inconsistent_prices_when_offer_is_off(category):
    product = _product(category, previous_price="90000")

    updated = update_product(product_id=product.id, price=Decimal("95000"))

    assert updated.price == Decimal("95000")
    assert updated.previous_price == Decimal("90000")
    assert updated.has_active_offer is False


# ---------------------------------------------------------------------------
# HU-7: API administrativa
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_create_product_exposes_on_sale_false_by_default(admin_client, category):
    response = admin_client.post(
        ADMIN_URL,
        data={
            "name": "Camiseta API",
            "description": "Descripción",
            "price": 75000,
            "previous_price": 90000,
            "material": "Algodón",
            "category_id": category.id,
        },
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()["on_sale"] is False


@pytest.mark.django_db
def test_ac_hu_7_1_admin_activates_offer(admin_client, category):
    product = _product(category, previous_price="90000")

    response = admin_client.patch(
        f"{ADMIN_URL}/{product.id}", data={"on_sale": True}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["on_sale"] is True
    product.refresh_from_db()
    assert product.on_sale is True


@pytest.mark.django_db
def test_ac_hu_7_2_admin_deactivates_offer_keeping_previous_price(admin_client, category):
    product = _product(category, previous_price="90000", on_sale=True)

    response = admin_client.patch(
        f"{ADMIN_URL}/{product.id}", data={"on_sale": False}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["on_sale"] is False
    assert data["previous_price"] == "90000"
    product.refresh_from_db()
    assert product.on_sale is False
    assert product.previous_price == Decimal("90000")


@pytest.mark.django_db
@pytest.mark.parametrize("previous_price", [None, 75000, 60000])
def test_ac_hu_7_3_admin_cannot_activate_offer_with_invalid_previous_price(
    admin_client, category, previous_price
):
    product = _product(category, previous_price="90000")

    response = admin_client.patch(
        f"{ADMIN_URL}/{product.id}",
        data={"on_sale": True, "previous_price": previous_price},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "previous_price" in str(response.json())
    product.refresh_from_db()
    assert product.on_sale is False
    assert product.previous_price == Decimal("90000")


@pytest.mark.django_db
def test_admin_can_clear_previous_price_with_null(admin_client, category):
    product = _product(category, previous_price="90000")

    response = admin_client.patch(
        f"{ADMIN_URL}/{product.id}", data={"previous_price": None}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["previous_price"] is None
    product.refresh_from_db()
    assert product.previous_price is None


# ---------------------------------------------------------------------------
# HU-6: catálogo público
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_ac_hu_6_1_public_shows_previous_price_when_offer_active(api_client, category):
    product = _product(category, previous_price="90000", on_sale=True, published=True)

    listing = api_client.get("/api/v1/products").json()
    detail = api_client.get(f"/api/v1/products/{product.slug}").json()

    for data in (listing[0], detail):
        assert data["on_sale"] is True
        assert data["price"] == "75000"
        assert data["previous_price"] == "90000"


@pytest.mark.django_db
def test_ac_hu_6_2_public_hides_previous_price_when_offer_inactive(api_client, category):
    product = _product(category, previous_price="90000", on_sale=False, published=True)

    listing = api_client.get("/api/v1/products").json()
    detail = api_client.get(f"/api/v1/products/{product.slug}").json()

    for data in (listing[0], detail):
        assert data["on_sale"] is False
        assert data["previous_price"] is None
        assert data["price"] == "75000"


@pytest.mark.django_db
@pytest.mark.parametrize("previous_price", [None, "75000", "60000"])
def test_ac_hu_6_3_public_hides_inconsistent_offer(api_client, category, previous_price):
    product = _product(category, published=True)
    # Datos inconsistentes forzados directamente en BD (sin pasar por el servicio).
    Product.objects.filter(pk=product.pk).update(
        on_sale=True,
        previous_price=Decimal(previous_price) if previous_price else None,
    )

    detail = api_client.get(f"/api/v1/products/{product.slug}").json()

    assert detail["on_sale"] is False
    assert detail["previous_price"] is None
    assert detail["price"] == "75000"
