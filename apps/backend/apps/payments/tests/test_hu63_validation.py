import pytest
from django.core.cache import cache

from apps.payments.services import ONLY_DEBIT_MESSAGE


@pytest.fixture(autouse=True)
def _reset_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
def test_pse_payment_reports_format_and_missing_fields_together(customer_api, pending_order):
    response = customer_api.post(
        f"/api/v1/orders/{pending_order.order_number}/payments",
        {
            "method": "pse",
            "phone_area_code": "abc",
            "zip_code": "xyz",
        },
        format="json",
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert set(body["fields"].keys()) == {
        "financial_institution",
        "entity_type",
        "identification_type",
        "identification_number",
        "phone_area_code",
        "phone_number",
        "zip_code",
        "street_number",
        "neighborhood",
    }
    assert "Ingresa un indicativo válido" in body["fields"]["phone_area_code"][0]
    assert "Ingresa un código postal válido" in body["fields"]["zip_code"][0]


@pytest.mark.django_db
def test_debit_payment_reports_missing_token_and_non_debit_card_together(
    customer_api, pending_order
):
    response = customer_api.post(
        f"/api/v1/orders/{pending_order.order_number}/payments",
        {
            "method": "debit_card",
            "payment_method_id": "visa",
            "payment_type": "credit_card",
        },
        format="json",
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert set(body["fields"].keys()) == {"token", "payment_method_id"}
    assert body["fields"]["payment_method_id"] == [ONLY_DEBIT_MESSAGE]


@pytest.mark.django_db
def test_debit_payment_preserves_only_debit_allowed_code_when_only_error(
    customer_api, pending_order
):
    response = customer_api.post(
        f"/api/v1/orders/{pending_order.order_number}/payments",
        {
            "method": "debit_card",
            "token": "a" * 32,
            "payment_method_id": "visa",
            "payment_type": "credit_card",
        },
        format="json",
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "only_debit_allowed"
    assert body["fields"] == {"payment_method_id": [ONLY_DEBIT_MESSAGE]}
