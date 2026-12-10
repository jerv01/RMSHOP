from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory

from apps.core.exceptions import api_exception_handler


def test_unhandled_exception_returns_generic_spanish_500_without_technical_details():
    request = APIRequestFactory().get("/api/v1/boom")
    exc = RuntimeError("psycopg.OperationalError: password authentication failed for user postgres")

    response = api_exception_handler(exc, {"request": request})

    assert response.status_code == 500
    body = response.data
    assert body == {
        "code": "internal_error",
        "message": "Ocurrió un error inesperado. Intenta de nuevo.",
        "fields": {},
    }
    assert "postgres" not in body["message"]
    assert "OperationalError" not in body["message"]


def test_validation_error_preserves_multiple_fields():
    request = APIRequestFactory().post("/api/v1/test")
    exc = ValidationError(
        {
            "address_line": ["Ingresa la dirección de entrega."],
            "phone": ["Ingresa un teléfono válido (solo números)."],
        }
    )

    response = api_exception_handler(exc, {"request": request})

    assert response.status_code == 400
    assert response.data["code"] == "validation_error"
    assert set(response.data["fields"].keys()) == {"address_line", "phone"}
