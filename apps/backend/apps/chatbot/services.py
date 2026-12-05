import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dt_time

from django.conf import settings
from django.db.models import F
from django.utils import timezone
from google.genai import types

from apps.chatbot import gemini, tools
from apps.chatbot.exceptions import ChatbotNotConfigured, ChatbotTimeout, ChatLimitReached
from apps.chatbot.models import ChatUsage
from apps.chatbot.prompts import (
    FALLBACK_REPLY,
    OUT_OF_SCOPE_REPLY,
    OUT_OF_SCOPE_TOKEN,
    SYSTEM_PROMPT,
)
from apps.users.models import User

logger = logging.getLogger(__name__)

# Rondas de herramientas por mensaje antes de exigir una respuesta de texto.
MAX_TOOL_ROUNDS = 3


class ReplyStatus:
    OK = "ok"
    OUT_OF_SCOPE = "out_of_scope"
    FALLBACK = "fallback"


# --- Límite de uso (HU-51) -------------------------------------------------------------------


def current_period() -> date:
    """Día local (America/Bogota): el límite se reinicia a medianoche."""
    return timezone.localdate()


def _period_end(period: date) -> datetime:
    return timezone.make_aware(datetime.combine(period + timedelta(days=1), dt_time.min))


def get_usage(*, user: User) -> dict:
    period = current_period()
    used = (
        ChatUsage.objects.filter(user=user, period_start=period)
        .values_list("message_count", flat=True)
        .first()
        or 0
    )
    limit = settings.CHATBOT_DAILY_LIMIT
    return {
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used),
        "resets_at": _period_end(period),
    }


def reserve_message(*, user: User) -> date:
    """Descuenta un mensaje del cupo antes de llamar al modelo.

    El incremento es un único UPDATE condicionado (`message_count < límite`), así que ni
    peticiones paralelas ni varias pestañas o conversaciones superan el límite.
    """
    period = current_period()
    usage, _ = ChatUsage.objects.get_or_create(user=user, period_start=period)
    updated = ChatUsage.objects.filter(
        pk=usage.pk, message_count__lt=settings.CHATBOT_DAILY_LIMIT
    ).update(message_count=F("message_count") + 1, updated_at=timezone.now())
    if not updated:
        raise ChatLimitReached()
    return period


def release_message(*, user: User, period: date) -> None:
    """Devuelve el mensaje al cupo: una respuesta vacía o fallida no cuenta (AC-HU-51-4)."""
    ChatUsage.objects.filter(user=user, period_start=period, message_count__gt=0).update(
        message_count=F("message_count") - 1, updated_at=timezone.now()
    )


# --- Conversación (HU-50, HU-52) -------------------------------------------------------------


@dataclass
class ChatResult:
    reply: str
    status: str
    products: list[dict] = field(default_factory=list)


def _build_contents(history: list[dict], message: str) -> list[types.Content]:
    """Historial reciente (solo texto, roles user/model) más el mensaje nuevo.

    Solo viajan los textos de la conversación: nunca nombre, correo ni dirección del cliente.
    """
    recent = history[-settings.CHATBOT_MAX_HISTORY :]
    contents = [
        types.Content(role=item["role"], parts=[types.Part.from_text(text=item["text"])])
        for item in recent
        if item.get("text", "").strip()
    ]
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))
    return contents


def _clean_reply(text: str) -> str:
    """Quita marcas de Markdown que el modelo pueda colar; el chat muestra texto plano."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^\s*[*-]\s+", "• ", text)
    return text.strip()


def _classify(text: str, collector: tools.ProductCollector) -> ChatResult:
    clean = _clean_reply(text or "")
    if not clean:
        return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)
    if OUT_OF_SCOPE_TOKEN in clean.upper():
        return ChatResult(reply=OUT_OF_SCOPE_REPLY, status=ReplyStatus.OUT_OF_SCOPE)
    return ChatResult(reply=clean, status=ReplyStatus.OK, products=collector.as_cards())


def _run_conversation(*, message: str, history: list[dict]) -> ChatResult:
    contents = _build_contents(history, message)
    collector = tools.ProductCollector()
    deadline = time.monotonic() + settings.GEMINI_TIMEOUT_SECONDS

    for round_number in range(MAX_TOOL_ROUNDS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ChatbotTimeout()
        turn = gemini.generate(
            contents,
            system_instruction=SYSTEM_PROMPT,
            tools=tools.TOOL_DECLARATIONS,
            timeout_seconds=remaining,
        )
        if turn.blocked:
            return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)
        if not turn.function_calls:
            return _classify(turn.text, collector)
        if round_number == MAX_TOOL_ROUNDS:
            break

        if turn.raw_content is not None:
            contents.append(turn.raw_content)
        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_function_response(
                        name=call.name,
                        response=tools.execute(call.name, call.args, collector=collector),
                        id=call.id,
                    )
                    for call in turn.function_calls
                ],
            )
        )

    return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)


def answer_message(*, user: User, message: str, history: list[dict]) -> dict:
    """Responde un mensaje del cliente autenticado y devuelve también su uso actualizado.

    La conversación no se guarda en el servidor (AC-HU-50-5); solo se cuenta el uso.
    """
    if not settings.GEMINI_API_KEY:
        raise ChatbotNotConfigured()

    period = reserve_message(user=user)
    started = time.monotonic()
    try:
        result = _run_conversation(message=message, history=history)
    except Exception as exc:  # Error del SDK, red o tiempo agotado: respuesta de respaldo.
        # Solo el tipo de error: el mensaje del cliente nunca va al log.
        logger.warning("chatbot: fallo al consultar Gemini (%s)", type(exc).__name__)
        result = ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)

    if result.status == ReplyStatus.FALLBACK:
        release_message(user=user, period=period)

    logger.info(
        "chatbot: respuesta user_id=%s status=%s latency_ms=%d",
        user.pk,
        result.status,
        (time.monotonic() - started) * 1000,
    )
    return {
        "reply": result.reply,
        "status": result.status,
        "products": result.products,
        "usage": get_usage(user=user),
    }
