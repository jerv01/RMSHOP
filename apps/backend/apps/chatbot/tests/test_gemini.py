import time
from unittest.mock import patch

import pytest
from google.genai import errors as genai_errors
from google.genai import types

from apps.chatbot import gemini


def _response(*parts: types.Part, finish_reason=types.FinishReason.STOP):
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=list(parts)),
                finish_reason=finish_reason,
            )
        ]
    )


def test_generate_enforces_total_deadline():
    """El plazo es total, aunque la llamada HTTP siga recibiendo datos."""

    def slow(*args, **kwargs):
        time.sleep(0.5)
        return gemini.ModelTurn(text="tarde")

    with patch.object(gemini, "_generate_content", slow):
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            gemini.generate([], system_instruction="", tools=[], timeout_seconds=0.1)
        assert time.monotonic() - started < 0.4


def test_hung_first_attempt_is_retried_within_the_total_deadline():
    calls = []

    def flaky(*args, timeout_seconds, **kwargs):
        calls.append(timeout_seconds)
        if len(calls) == 1:
            time.sleep(1)  # llamada colgada
        return gemini.ModelTurn(text="ok")

    with (
        patch.object(gemini, "_generate_content", flaky),
        patch.object(gemini, "FIRST_ATTEMPT_SECONDS", 0.1),
    ):
        turn = gemini.generate([], system_instruction="", tools=[], timeout_seconds=5)

    assert turn.text == "ok"
    assert calls[0] == pytest.approx(0.1)
    assert calls[1] > 4  # el reintento usa el tiempo restante


def test_server_error_is_retried_once():
    attempts = []

    def failing(*args, **kwargs):
        attempts.append(1)
        raise genai_errors.ServerError(503, {"error": {"message": "alta demanda"}})

    with patch.object(gemini, "_generate_content", failing):
        with pytest.raises(genai_errors.ServerError):
            gemini.generate([], system_instruction="", tools=[], timeout_seconds=5)

    assert len(attempts) == 2


def test_text_answer_ignores_thoughts():
    turn = gemini._to_model_turn(
        _response(
            types.Part(text="razonamiento interno", thought=True),
            types.Part.from_text(text="Hay stock."),
        )
    )

    assert turn.text == "Hay stock."
    assert turn.function_calls == []
    assert turn.blocked is False


def test_function_call_keeps_raw_content():
    turn = gemini._to_model_turn(
        _response(
            types.Part(
                function_call=types.FunctionCall(
                    name="get_availability", args={"product": "buzo"}, id="c1"
                )
            )
        )
    )

    assert turn.function_calls == [
        gemini.FunctionCallRequest(name="get_availability", args={"product": "buzo"}, id="c1")
    ]
    assert turn.raw_content is not None


def test_safety_block_and_empty_response_are_blocked():
    assert gemini._to_model_turn(_response(finish_reason=types.FinishReason.SAFETY)).blocked
    assert gemini._to_model_turn(types.GenerateContentResponse(candidates=[])).blocked


def test_thinking_is_minimal_for_each_model_family():
    assert gemini._thinking_config("gemini-2.5-flash").thinking_budget == 0
    assert gemini._thinking_config("gemini-3.5-flash").thinking_level == types.ThinkingLevel.MINIMAL
