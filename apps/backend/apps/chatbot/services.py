import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dt_time

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from google.genai import types

from apps.cart import services as cart_services
from apps.chatbot import cart_tools, gemini, tools
from apps.chatbot.exceptions import ChatbotNotConfigured, ChatbotTimeout, ChatLimitReached
from apps.chatbot.models import ChatUsage
from apps.chatbot.prompts import (
    CARD_DATA_REPLY,
    CART_ACTION_FAILED_REPLY,
    FALLBACK_REPLY,
    OUT_OF_SCOPE_REPLY,
    OUT_OF_SCOPE_TOKEN,
    SHIPPING_FEES,
    SYSTEM_PROMPT,
)
from apps.core.exceptions import ApiError
from apps.users.models import User

logger = logging.getLogger(__name__)

# Rondas de herramientas por mensaje antes de exigir una respuesta de texto.
MAX_TOOL_ROUNDS = 4

TOOL_DECLARATIONS = [
    types.Tool(function_declarations=[*tools.CATALOG_FUNCTIONS, *cart_tools.CART_FUNCTIONS])
]


class ReplyStatus:
    OK = "ok"
    OUT_OF_SCOPE = "out_of_scope"
    FALLBACK = "fallback"
    SENSITIVE_DATA = "sensitive_data"


# --- Datos de tarjeta (AC-HU-54-5) -----------------------------------------------------------

# 13 a 19 dígitos, con espacios o guiones opcionales entre ellos.
_CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _card_numbers(text: str) -> list[re.Match]:
    return [
        match
        for match in _CARD_CANDIDATE.finditer(text or "")
        if _luhn_valid(re.sub(r"\D", "", match.group()))
    ]


def contains_card_number(text: str) -> bool:
    return bool(_card_numbers(text))


def mask_card_numbers(text: str) -> str:
    """Reemplaza los números de tarjeta por `•••• 1234`: nunca llegan al modelo."""
    for match in reversed(_card_numbers(text)):
        last_four = re.sub(r"\D", "", match.group())[-4:]
        text = f"{text[: match.start()]}•••• {last_four}{text[match.end() :]}"
    return text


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
    actions: list[dict] = field(default_factory=list)
    cart_updated: bool = False
    checkout_ready: bool = False
    suggest_catalog: bool = False


def _build_contents(history: list[dict], message: str) -> list[types.Content]:
    """Historial reciente (solo texto, roles user/model) más el mensaje nuevo.

    Solo viajan los textos de la conversación: nunca nombre, correo ni dirección del cliente,
    ni números de tarjeta que hayan quedado en el historial.
    """
    recent = history[-settings.CHATBOT_MAX_HISTORY :]
    contents = [
        types.Content(
            role=item["role"],
            parts=[types.Part.from_text(text=mask_card_numbers(item["text"]))],
        )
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


_PRICE = re.compile(r"\$\s*(\d{1,3}(?:[.,]\d{3})+|\d+)")


def _cites_unknown_prices(text: str, context: tools.ToolContext) -> bool:
    """AC-HU-52b-4: un precio que no salió de las herramientas delata un producto inventado.

    Se aceptan los precios devueltos, sus múltiplos por cantidad, las tarifas de envío y los
    totales más envío.
    """
    known = context.amounts()
    factors = range(1, cart_tools.MAX_QUANTITY + 1)
    allowed = {amount * factor for amount in known for factor in factors} | set(SHIPPING_FEES)
    allowed |= {amount + fee for amount in known for fee in SHIPPING_FEES}
    for match in _PRICE.finditer(text):
        amount = int(re.sub(r"\D", "", match.group(1)))
        if amount >= 1000 and amount not in allowed:
            return True
    return False


def _classify(text: str, context: tools.ToolContext) -> ChatResult:
    clean = _clean_reply(text or "")
    if not clean:
        return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)
    if OUT_OF_SCOPE_TOKEN in clean.upper():
        return ChatResult(reply=OUT_OF_SCOPE_REPLY, status=ReplyStatus.OUT_OF_SCOPE)
    if _cites_unknown_prices(clean, context):
        logger.warning("chatbot: respuesta descartada por citar precios desconocidos")
        return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)
    return ChatResult(
        reply=clean,
        status=ReplyStatus.OK,
        products=context.collector.as_cards(),
        checkout_ready=context.checkout_ready,
        suggest_catalog=context.suggest_catalog,
    )


def _apply_actions(*, user: User, actions: list[tools.CartAction]) -> str | None:
    """Aplica en una sola transacción los cambios validados por las herramientas.

    Usa los mismos servicios que el carrito de la tienda. Si alguno falla (por ejemplo, otro
    cliente reservó el stock entretanto), se revierte todo y se devuelve el motivo.
    """
    handlers = {
        "add": lambda action: cart_services.add_to_cart(
            user=user, variant_id=action.variant_id, quantity=action.quantity
        ),
        "update": lambda action: cart_services.update_cart_item_quantity(
            user=user, item_id=action.item_id, quantity=action.quantity
        ),
        "remove": lambda action: cart_services.remove_from_cart(user=user, item_id=action.item_id),
        "re_reserve": lambda action: cart_services.re_reserve_cart_item(
            user=user, item_id=action.item_id
        ),
    }
    try:
        with transaction.atomic():
            for action in actions:
                handlers[action.kind](action)
    except ApiError as exc:
        return str(exc.detail)
    except Exception as exc:  # Ítem borrado, producto despublicado, etc.
        logger.warning("chatbot: no se pudo aplicar la acción del carrito (%s)", type(exc).__name__)
        return "El producto ya no está disponible."
    return None


def _run_conversation(
    *, context: tools.ToolContext, message: str, history: list[dict]
) -> ChatResult:
    contents = _build_contents(history, message)
    deadline = time.monotonic() + settings.GEMINI_TIMEOUT_SECONDS

    for round_number in range(MAX_TOOL_ROUNDS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ChatbotTimeout()
        turn = gemini.generate(
            contents,
            system_instruction=SYSTEM_PROMPT,
            tools=TOOL_DECLARATIONS,
            timeout_seconds=remaining,
        )
        if turn.blocked:
            return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)
        if not turn.function_calls:
            return _classify(turn.text, context)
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
                        response=tools.execute(call.name, call.args, context=context),
                        id=call.id,
                    )
                    for call in turn.function_calls
                ],
            )
        )

    return ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)


def answer_message(*, user: User, message: str, history: list[dict]) -> dict:
    """Responde un mensaje del cliente autenticado y devuelve también su uso actualizado.

    La conversación no se guarda en el servidor (AC-HU-50-5); solo se cuenta el uso. Los
    cambios del carrito pedidos en la conversación se aplican solo si la respuesta es válida.
    """
    if not settings.GEMINI_API_KEY:
        raise ChatbotNotConfigured()

    # AC-HU-54-5: con datos de tarjeta no se llama al modelo ni se descuenta el cupo.
    if contains_card_number(message):
        logger.info("chatbot: mensaje con datos de tarjeta bloqueado user_id=%s", user.pk)
        return _payload(
            ChatResult(reply=CARD_DATA_REPLY, status=ReplyStatus.SENSITIVE_DATA), user=user
        )

    period = reserve_message(user=user)
    started = time.monotonic()
    context = tools.ToolContext(user=user)
    try:
        result = _run_conversation(context=context, message=message, history=history)
    except Exception as exc:  # Error del SDK, red o tiempo agotado: respuesta de respaldo.
        # Solo el tipo de error: el mensaje del cliente nunca va al log.
        logger.warning("chatbot: fallo al consultar Gemini (%s)", type(exc).__name__)
        result = ChatResult(reply=FALLBACK_REPLY, status=ReplyStatus.FALLBACK)

    if result.status == ReplyStatus.OK and context.actions:
        error = _apply_actions(user=user, actions=context.actions)
        if error:
            result = ChatResult(
                reply=CART_ACTION_FAILED_REPLY.format(reason=error), status=ReplyStatus.OK
            )
        else:
            result.actions = [action.as_dict() for action in context.actions]
            result.cart_updated = True

    if result.status == ReplyStatus.FALLBACK:
        release_message(user=user, period=period)

    logger.info(
        "chatbot: respuesta user_id=%s status=%s latency_ms=%d",
        user.pk,
        result.status,
        (time.monotonic() - started) * 1000,
    )
    return _payload(result, user=user)


def _payload(result: ChatResult, *, user: User) -> dict:
    return {
        "reply": result.reply,
        "status": result.status,
        "products": result.products,
        "actions": result.actions,
        "cart_updated": result.cart_updated,
        "checkout_ready": result.checkout_ready,
        "suggest_catalog": result.suggest_catalog,
        "usage": get_usage(user=user),
    }
