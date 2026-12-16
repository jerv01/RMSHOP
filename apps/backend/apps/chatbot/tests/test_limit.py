"""Límite de uso por cliente."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time

from apps.chatbot.models import ChatUsage
from apps.chatbot.tests.conftest import AUTH, URL, USAGE_URL, make_claims, text_turn

BOGOTA = ZoneInfo("America/Bogota")


def _send(api_client, text="Hola"):
    return api_client.post(URL, {"message": text}, format="json", **AUTH)


@pytest.mark.django_db
def test_under_limit_gets_normal_answers(api_client, verify_token, fake_gemini, settings):
    """Por debajo del límite, los mensajes se responden con normalidad."""
    settings.CHATBOT_DAILY_LIMIT = 3

    responses = [_send(api_client) for _ in range(2)]

    assert all(response.status_code == 200 for response in responses)
    assert responses[-1].json()["usage"] == {
        "used": 2,
        "limit": 3,
        "remaining": 1,
        "resets_at": responses[-1].json()["usage"]["resets_at"],
    }


@pytest.mark.django_db
def test_last_allowed_message_is_answered_then_blocked(
    api_client, verify_token, fake_gemini, settings
):
    """El último mensaje se responde; el siguiente se bloquea."""
    settings.CHATBOT_DAILY_LIMIT = 2
    fake_gemini.queue(text_turn("uno"), text_turn("dos"), text_turn("no debería llegar"))

    _send(api_client)
    last = _send(api_client)
    blocked = _send(api_client)

    assert last.status_code == 200
    assert last.json()["reply"] == "dos"
    assert last.json()["usage"]["remaining"] == 0
    assert blocked.status_code == 429
    assert blocked.json() == {
        "code": "chat_limit_reached",
        "message": "Has alcanzado tu límite de uso.",
        "fields": {},
    }
    assert len(fake_gemini.calls) == 2


@pytest.mark.django_db
def test_limit_counts_every_conversation_of_the_customer(
    api_client, verify_token, fake_gemini, settings
):
    """No se evade abriendo varias conversaciones: el límite es por cliente, no por chat."""
    settings.CHATBOT_DAILY_LIMIT = 2

    _send(api_client, "Conversación A")
    api_client.post(
        URL,
        {"message": "Conversación B", "history": [{"role": "user", "text": "otra"}]},
        format="json",
        **AUTH,
    )

    assert _send(api_client, "Conversación C").status_code == 429


@pytest.mark.django_db
def test_limit_is_per_customer(api_client, verify_token, fake_gemini, settings):
    settings.CHATBOT_DAILY_LIMIT = 1
    _send(api_client)

    verify_token.return_value = make_claims(sub="otro_cliente", email="otro@example.com")

    assert _send(api_client).status_code == 200


@pytest.mark.django_db
def test_limit_resets_next_local_day(api_client, verify_token, fake_gemini, settings):
    settings.CHATBOT_DAILY_LIMIT = 1

    with freeze_time(datetime(2026, 12, 4, 23, 30, tzinfo=BOGOTA)):
        assert _send(api_client).status_code == 200
        assert _send(api_client).status_code == 429
        assert api_client.get(USAGE_URL, **AUTH).json()["resets_at"] == "2026-12-05T00:00:00-05:00"

    with freeze_time(datetime(2026, 12, 5, 0, 1, tzinfo=BOGOTA)):
        assert _send(api_client).status_code == 200


@pytest.mark.django_db
def test_usage_endpoint(api_client, verify_token, fake_gemini):
    _send(api_client)

    response = api_client.get(USAGE_URL, **AUTH)

    assert response.status_code == 200
    assert response.json()["used"] == 1
    assert response.json()["remaining"] == 19


def test_usage_table_stores_no_message_content():
    """Solo se guarda la cantidad de uso."""
    fields = {field.name for field in ChatUsage._meta.get_fields()}
    assert fields == {"id", "user", "period_start", "message_count", "updated_at"}
