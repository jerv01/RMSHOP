from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.legal.models import LegalDocument, PostSaleContact
from apps.users.clerk import ClerkClaims
from apps.users.models import User

AUTH_HEADER = {"HTTP_AUTHORIZATION": "Bearer token-simulado"}


@pytest.fixture
def login():
    """Autentica las peticiones como el usuario local solicitado sin llamar a Clerk."""
    with patch("apps.users.authentication.verify_session_token") as mock:

        def _login(*, role=None, sub="user_legal_1", email="legal@rmshop.test"):
            User.objects.get_or_create(
                clerk_user_id=sub,
                defaults={"email": email, "first_name": "Admin", "last_name": "RM"},
            )
            mock.return_value = ClerkClaims(sub=sub, email=email, role=role)

        yield _login


@pytest.mark.django_db
def test_public_data_policy_returns_document_without_whatsapp(api_client):
    response = api_client.get("/api/v1/legal/datos-personales")

    assert response.status_code == 200
    body = response.json()
    assert body["slug"] == "datos-personales"
    assert body["title"]
    assert body["content"]
    assert body["updated_at"]
    # AC-HU-58-3: WhatsApp nunca aparece en tratamiento de datos personales.
    assert body["post_sale_contact"] is None


@pytest.mark.django_db
@pytest.mark.parametrize("slug", ["terminos", "garantias"])
def test_public_terms_and_warranty_include_whatsapp_contact(api_client, slug):
    response = api_client.get(f"/api/v1/legal/{slug}")

    assert response.status_code == 200
    body = response.json()
    assert body["slug"] == slug
    assert body["title"]
    assert body["content"]
    assert body["updated_at"]
    contact = body["post_sale_contact"]
    assert contact is not None
    assert contact["whatsapp_url"].startswith("https://wa.me/")
    assert contact["display_number"].startswith("+")


@pytest.mark.django_db
def test_public_unknown_slug_returns_404(api_client):
    response = api_client.get("/api/v1/legal/desconocido")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("get", "/api/v1/admin/legal", None),
        ("patch", "/api/v1/admin/legal/documents/terminos", {"title": "Nuevo"}),
        ("patch", "/api/v1/admin/legal/contact", {"whatsapp_number": "573115550199"}),
    ],
)
def test_admin_legal_endpoints_require_admin_role(api_client, login, method, path, payload):
    client_fn = getattr(api_client, method)

    anon_response = client_fn(path, data=payload)
    assert anon_response.status_code == 401

    login(role=None, sub="customer_1", email="cliente@rmshop.test")
    customer_response = client_fn(path, data=payload, **AUTH_HEADER)
    assert customer_response.status_code == 403


@pytest.mark.django_db
def test_admin_legal_overview_lists_canonical_documents_and_contact(api_client, login):
    login(role="admin")

    response = api_client.get("/api/v1/admin/legal", **AUTH_HEADER)

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "no-store"
    body = response.json()
    assert [doc["slug"] for doc in body["documents"]] == [
        "datos-personales",
        "terminos",
        "garantias",
    ]
    assert body["post_sale_contact"]["whatsapp_url"].startswith("https://wa.me/")


@pytest.mark.django_db
def test_admin_can_update_legal_document_and_refresh_updated_at(api_client, login):
    login(role="admin")
    old_date = timezone.now() - timedelta(days=5)
    LegalDocument.objects.filter(slug="garantias").update(updated_at=old_date)

    response = api_client.patch(
        "/api/v1/admin/legal/documents/garantias",
        data={"title": "Política de Garantías 2027", "content": "Plazo de 30 días calendario."},
        **AUTH_HEADER,
    )

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "no-store"
    updated = response.json()
    assert updated["title"] == "Política de Garantías 2027"
    assert updated["content"] == "Plazo de 30 días calendario."
    assert updated["updated_at"] != old_date.isoformat()

    public_response = api_client.get("/api/v1/legal/garantias")
    assert public_response.status_code == 200
    assert public_response.json()["title"] == "Política de Garantías 2027"
    assert public_response.json()["content"] == "Plazo de 30 días calendario."


@pytest.mark.django_db
def test_admin_rejects_blank_legal_document_fields(api_client, login):
    login(role="admin")

    response = api_client.patch(
        "/api/v1/admin/legal/documents/terminos",
        data={"title": "   ", "content": ""},
        **AUTH_HEADER,
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert "title" in body["fields"]
    assert "content" in body["fields"]


@pytest.mark.django_db
def test_admin_can_update_whatsapp_contact_and_exposes_only_on_terms_and_warranty(
    api_client, login
):
    login(role="admin")

    response = api_client.patch(
        "/api/v1/admin/legal/contact",
        data={
            "whatsapp_number": "+57 (311) 555-0199",
            "whatsapp_message": "Hola RM Shop, quiero gestionar una garantía",
        },
        **AUTH_HEADER,
    )

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "no-store"
    contact = response.json()
    assert contact["whatsapp_number"] == "573115550199"
    assert contact["display_number"] == "+57 311 555 0199"
    assert contact["whatsapp_url"] == (
        "https://wa.me/573115550199?text=Hola%20RM%20Shop%2C%20quiero%20gestionar%20una%20garant%C3%ADa"
    )
    assert PostSaleContact.objects.get(pk=1).whatsapp_number == "573115550199"

    terms_body = api_client.get("/api/v1/legal/terminos").json()
    warranty_body = api_client.get("/api/v1/legal/garantias").json()
    data_policy_body = api_client.get("/api/v1/legal/datos-personales").json()
    assert terms_body["post_sale_contact"]["display_number"] == "+57 311 555 0199"
    assert warranty_body["post_sale_contact"]["display_number"] == "+57 311 555 0199"
    assert data_policy_body["post_sale_contact"] is None


@pytest.mark.django_db
@pytest.mark.parametrize("raw_number", ["abc", "123", "+57 311 abc"])
def test_admin_rejects_invalid_whatsapp_number(api_client, login, raw_number):
    login(role="admin")

    response = api_client.patch(
        "/api/v1/admin/legal/contact",
        data={"whatsapp_number": raw_number},
        **AUTH_HEADER,
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert "whatsapp_number" in body["fields"]
