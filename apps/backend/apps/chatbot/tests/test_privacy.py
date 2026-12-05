"""AC-HU-52-5 y AC-HU-50-5: privacidad de la conversación."""

import logging

import pytest

from apps.chatbot.tests.conftest import (
    AUTH,
    PRIVATE_EMAIL,
    PRIVATE_FIRST_NAME,
    PRIVATE_LAST_NAME,
    URL,
    call_turn,
    text_turn,
)


@pytest.mark.django_db
def test_personal_data_is_never_sent_to_the_model(api_client, verify_token, fake_gemini, catalog):
    fake_gemini.queue(
        call_turn("get_availability", product="buzo", color="negro", size="M"),
        text_turn("Sí hay."),
    )

    api_client.post(URL, {"message": "¿Hay buzo negro talla M?"}, format="json", **AUTH)

    sent = fake_gemini.sent_text()
    assert len(fake_gemini.calls) == 2
    for private in (PRIVATE_EMAIL, PRIVATE_FIRST_NAME, PRIVATE_LAST_NAME, "user_chat"):
        assert private not in sent


@pytest.mark.django_db
def test_message_content_is_not_logged(api_client, verify_token, fake_gemini, caplog):
    secret = "mensaje-que-no-debe-quedar-en-logs"
    fake_gemini.queue(RuntimeError(secret))

    with caplog.at_level(logging.DEBUG, logger="apps.chatbot"):
        api_client.post(URL, {"message": secret}, format="json", **AUTH)

    assert caplog.records
    assert secret not in caplog.text


@pytest.mark.django_db
def test_conversations_are_not_shared_between_customers(api_client, verify_token, fake_gemini):
    """Cada petición solo lleva el historial que envía el propio navegador."""
    api_client.post(URL, {"message": "Mensaje del cliente A"}, format="json", **AUTH)
    api_client.post(URL, {"message": "Mensaje del cliente B"}, format="json", **AUTH)

    second_call = fake_gemini.sent_text().split("Mensaje del cliente A", 1)[1]
    assert "Mensaje del cliente A" not in second_call
    assert len(fake_gemini.calls[1]["contents"]) == 1
