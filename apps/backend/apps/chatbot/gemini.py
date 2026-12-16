"""Envoltorio del SDK google-genai. Es el único punto que habla con Gemini (y que se simula en
las pruebas): devuelve un `ModelTurn` ya normalizado."""

import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from django.conf import settings
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

# Motivos de corte que significan que el modelo no dio una respuesta utilizable.
_BLOCKED_FINISH_REASONS = {
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
    types.FinishReason.MALFORMED_FUNCTION_CALL,
    types.FinishReason.UNEXPECTED_TOOL_CALL,
    types.FinishReason.TOO_MANY_TOOL_CALLS,
    types.FinishReason.MISSING_THOUGHT_SIGNATURE,
    types.FinishReason.MALFORMED_RESPONSE,
    types.FinishReason.MODEL_ARMOR,
    types.FinishReason.OTHER,
}


_MIN_SERVER_TIMEOUT_SECONDS = 10

# Plazo del primer intento: pasado este tiempo se considera colgado y se reintenta.
FIRST_ATTEMPT_SECONDS = 4.0

# Hilos para las llamadas a Gemini. La llamada solo hace HTTP: las herramientas, que usan la
# base de datos, se ejecutan en el hilo de la petición.
_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="gemini")


@dataclass(frozen=True)
class FunctionCallRequest:
    name: str
    args: dict[str, Any]
    id: str | None = None


@dataclass
class ModelTurn:
    text: str = ""
    function_calls: list[FunctionCallRequest] = field(default_factory=list)
    # Contenido original del modelo: se reenvía tal cual en las rondas de herramientas para
    # conservar las firmas de razonamiento que exige Gemini.
    raw_content: types.Content | None = None
    blocked: bool = False


@lru_cache(maxsize=1)
def _client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def generate(
    contents: list[types.Content],
    *,
    system_instruction: str,
    tools: list[types.Tool],
    timeout_seconds: float,
) -> ModelTurn:
    """Pide un turno al modelo dentro de un plazo total estricto.

    Gemini suele responder en ~1 s, pero a veces una llamada se queda colgada. Por eso el
    primer intento se corta a los `FIRST_ATTEMPT_SECONDS` y se reintenta una vez con el tiempo
    que quede (también ante errores 5xx). Si no hay respuesta a tiempo lanza `TimeoutError`.
    """
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception = TimeoutError("Gemini no respondió a tiempo.")
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        budget = remaining if attempt else min(remaining, FIRST_ATTEMPT_SECONDS)
        try:
            return _attempt(
                contents,
                system_instruction=system_instruction,
                tools=tools,
                timeout_seconds=budget,
            )
        except (TimeoutError, genai_errors.ServerError) as exc:
            last_error = exc
    raise last_error


def _attempt(
    contents: list[types.Content],
    *,
    system_instruction: str,
    tools: list[types.Tool],
    timeout_seconds: float,
) -> ModelTurn:
    """Un intento en un hilo, para imponer el plazo aunque la lectura HTTP siga abierta.

    Si se vence, la llamada en curso termina sola en segundo plano.
    """
    future = _executor.submit(
        _generate_content,
        contents,
        system_instruction=system_instruction,
        tools=tools,
        timeout_seconds=timeout_seconds,
    )
    try:
        return future.result(timeout=timeout_seconds)
    except FutureTimeoutError as exc:
        future.cancel()
        raise TimeoutError("Gemini no respondió a tiempo.") from exc


def _generate_content(
    contents: list[types.Content],
    *,
    system_instruction: str,
    tools: list[types.Tool],
    timeout_seconds: float,
) -> ModelTurn:
    response = _client(settings.GEMINI_API_KEY).models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=tools,
            temperature=0.2,
            max_output_tokens=2048,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=_thinking_config(settings.GEMINI_MODEL),
            http_options=types.HttpOptions(
                timeout=max(1, int(timeout_seconds * 1000)),
                # Gemini no acepta plazos de servidor menores de 10 s; el SDK copiaría el
                # `timeout` aquí, así que se fija aparte.
                headers={"X-Server-Timeout": str(_MIN_SERVER_TIMEOUT_SECONDS)},
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        ),
    )
    return _to_model_turn(response)


def _thinking_config(model: str) -> types.ThinkingConfig:
    """Razonamiento mínimo: las consultas son simples y la respuesta debe llegar en 10 s."""
    if model.startswith("gemini-2."):
        return types.ThinkingConfig(thinking_budget=0)
    return types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)


def _to_model_turn(response: types.GenerateContentResponse) -> ModelTurn:
    if response.prompt_feedback and response.prompt_feedback.block_reason:
        return ModelTurn(blocked=True)
    candidate = response.candidates[0] if response.candidates else None
    if candidate is None:
        return ModelTurn(blocked=True)

    parts = (candidate.content.parts if candidate.content else None) or []
    text = "".join(part.text for part in parts if part.text and not part.thought)
    calls = [
        FunctionCallRequest(
            name=part.function_call.name or "",
            args=dict(part.function_call.args or {}),
            id=part.function_call.id,
        )
        for part in parts
        if part.function_call
    ]
    blocked = candidate.finish_reason in _BLOCKED_FINISH_REASONS and not text and not calls
    return ModelTurn(
        text=text, function_calls=calls, raw_content=candidate.content, blocked=blocked
    )
