from unittest.mock import patch

import pytest

from apps.core.models import DEFAULT_INSTAGRAM_URL, INSTAGRAM_LABEL, SiteConfig
from apps.users.clerk import ClerkClaims
from apps.users.models import User

AUTH_HEADER = {"HTTP_AUTHORIZATION": "Bearer token-simulado"}


@pytest.fixture
def login():
    with patch("apps.users.authentication.verify_session_token") as mock:

        def _login(*, role=None, sub="user_core_1", email="admin@rmshop.test"):
            User.objects.get_or_create(
                clerk_user_id=sub,
                defaults={"email": email, "first_name": "Admin", "last_name": "RM"},
            )
            mock.return_value = ClerkClaims(sub=sub, email=email, role=role)

        yield _login


@pytest.mark.django_db
def test_public_site_config_returns_only_instagram_with_accessible_label(api_client):
    response = api_client.get("/api/v1/site-config")

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "public, max-age=300"
    body = response.json()
    assert body["instagram"] == {
        "url": DEFAULT_INSTAGRAM_URL,
        "label": INSTAGRAM_LABEL,
    }
    # Solo Instagram: sin WhatsApp ni otras redes sociales (HU-64, AC-HU-58-3).
    assert set(body.keys()) == {"instagram", "updated_at"}


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "payload"),
    [
        ("get", None),
        ("patch", {"instagram_url": "https://www.instagram.com/rm_marca/"}),
    ],
)
def test_admin_site_config_requires_admin_role(api_client, login, method, payload):
    client_fn = getattr(api_client, method)

    anon_response = client_fn("/api/v1/admin/site-config", data=payload)
    assert anon_response.status_code == 401

    login(role=None, sub="customer_site_1", email="cliente@rmshop.test")
    customer_response = client_fn("/api/v1/admin/site-config", data=payload, **AUTH_HEADER)
    assert customer_response.status_code == 403


@pytest.mark.django_db
def test_admin_can_update_and_normalize_instagram_url(api_client, login):
    login(role="admin")

    get_response = api_client.get("/api/v1/admin/site-config", **AUTH_HEADER)
    assert get_response.status_code == 200
    assert get_response.headers.get("Cache-Control") == "no-store"

    patch_response = api_client.patch(
        "/api/v1/admin/site-config",
        data={"instagram_url": "https://instagram.com/rm.oficial"},
        **AUTH_HEADER,
    )

    assert patch_response.status_code == 200
    assert patch_response.headers.get("Cache-Control") == "no-store"
    assert patch_response.json()["instagram"] == {
        "url": "https://www.instagram.com/rm.oficial/",
        "label": "Instagram de RM",
    }
    assert SiteConfig.objects.get(pk=1).instagram_url == "https://www.instagram.com/rm.oficial/"

    public_response = api_client.get("/api/v1/site-config")
    assert public_response.status_code == 200
    assert public_response.json()["instagram"]["url"] == "https://www.instagram.com/rm.oficial/"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "invalid_url",
    [
        "",
        "http://www.instagram.com/rmshop/",
        "https://www.facebook.com/rmshop",
        "https://wa.me/573000000000",
        "https://instagram.com.evil.com/rmshop",
        "https://www.instagram.com/p/C12345/",
        "https://www.instagram.com/rmshop/?utm_source=ig_web",
        "https://www.instagram.com/rmshop/otro/",
    ],
)
def test_admin_rejects_non_instagram_or_invalid_urls(api_client, login, invalid_url):
    login(role="admin")

    response = api_client.patch(
        "/api/v1/admin/site-config",
        data={"instagram_url": invalid_url},
        **AUTH_HEADER,
    )

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert "instagram_url" in body["fields"]
