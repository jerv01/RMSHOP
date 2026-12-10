import pytest


@pytest.mark.django_db
def test_checkout_reports_all_invalid_fields_including_municipality(customer_api, cart_with_item):
    response = customer_api.post(
        "/api/v1/checkout",
        {
            "municipality": "Bogotá",
            "address_line": "   ",
            "recipient_name": "",
            "phone": "abc",
        },
        format="json",
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert set(body["fields"].keys()) == {
        "municipality",
        "address_line",
        "recipient_name",
        "phone",
    }
    assert "Solo enviamos a Cali, Palmira, Jamundí y Yumbo." in body["fields"]["municipality"]


@pytest.mark.django_db
def test_checkout_preserves_municipality_not_covered_code_when_only_error(
    customer_api, cart_with_item
):
    response = customer_api.post(
        "/api/v1/checkout",
        {
            "municipality": "Medellín",
            "address_line": "Calle 10 # 20-30",
            "recipient_name": "Ana Pérez",
            "phone": "3001234567",
        },
        format="json",
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "municipality_not_covered"
    assert set(body["fields"].keys()) == {"municipality"}
