"""HU-50: el chatbot solo funciona con sesión."""

import pytest

from apps.chatbot.models import ChatUsage
from apps.chatbot.tests.conftest import AUTH, URL, USAGE_URL
from apps.users.clerk import TokenVerificationFailed


@pytest.mark.django_db
def test_visitor_without_session_gets_401(api_client, fake_gemini):
    """AC-HU-50-2: un visitante no puede usar el chatbot."""
    response = api_client.post(URL, {"message": "¿Hay buzo negro talla M?"}, format="json")

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"
    assert fake_gemini.calls == []


@pytest.mark.django_db
def test_visitor_cannot_read_usage(api_client):
    assert api_client.get(USAGE_URL).status_code == 401


@pytest.mark.django_db
def test_expired_session_gets_401_and_nothing_is_counted(api_client, verify_token, fake_gemini):
    """AC-HU-50-3: con la sesión vencida se pide iniciar sesión y no se consume cupo."""
    verify_token.side_effect = TokenVerificationFailed("Token has expired")

    response = api_client.post(URL, {"message": "Hola"}, format="json", **AUTH)

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_failed"
    assert fake_gemini.calls == []
    assert not ChatUsage.objects.exists()


@pytest.mark.django_db
def test_missing_api_key_returns_503(api_client, verify_token, fake_gemini, settings):
    settings.GEMINI_API_KEY = ""

    response = api_client.post(URL, {"message": "Hola"}, format="json", **AUTH)

    assert response.status_code == 503
    assert response.json()["code"] == "chatbot_unavailable"
    assert not ChatUsage.objects.exists()
