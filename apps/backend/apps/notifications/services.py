"""Envío de correos transaccionales: bienvenida (HU-43) y pedidos (HU-46 a HU-49)."""

import logging
import smtplib
from datetime import timedelta

from anymail.exceptions import AnymailAPIError, AnymailRecipientsRefused
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import escape

from apps.orders.models import Order, OrderStatus
from apps.users.models import User

from .models import NotificationLog

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
RETRY_AFTER = timedelta(seconds=60)


def _is_permanent(exc: Exception) -> bool:
    """Errores que no se arreglan reintentando: dominio inexistente o destinatario rechazado."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused | AnymailRecipientsRefused):
        return True
    if isinstance(exc, smtplib.SMTPResponseException):
        return 500 <= exc.smtp_code < 600
    if isinstance(exc, AnymailAPIError):
        status = getattr(exc, "status_code", None)
        return status is not None and 400 <= status < 500 and status not in (408, 429)
    return False


def _welcome_message(user: User) -> EmailMultiAlternatives:
    name = user.first_name or "cliente"
    login_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/ingresar"
    text = (
        f"Hola, {name}.\n\n"
        f"Tu cuenta en RM Shop fue creada con el correo {user.email}.\n"
        f"Ya puedes iniciar sesión y comprar: {login_url}\n\n"
        "Si no creaste esta cuenta, ignora este mensaje.\n\n"
        "El equipo de RM Shop"
    )
    html = (
        f"<p>Hola, {escape(name)}.</p>"
        f"<p>Tu cuenta en RM Shop fue creada con el correo <strong>{escape(user.email)}</strong>."
        f'</p><p><a href="{escape(login_url)}">Inicia sesión y compra</a></p>'
        "<p>Si no creaste esta cuenta, ignora este mensaje.</p><p>El equipo de RM Shop</p>"
    )
    message = EmailMultiAlternatives(
        subject="Tu cuenta en RM Shop fue creada",
        body=text,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    message.attach_alternative(html, "text/html")
    return message


# --- Correos de pedido (HU-46 a HU-49) ------------------------------------------------------

E = NotificationLog.Event

# Estado de llegada -> correo. Un cambio genera a lo sumo un correo (HU-49, P-16).
_EVENT_BY_STATUS = {
    OrderStatus.PENDING_PAYMENT: E.ORDER_CREATED,
    OrderStatus.PAYMENT_APPROVED: E.PAYMENT_APPROVED,
    OrderStatus.PAYMENT_REJECTED: E.PAYMENT_REJECTED,
    OrderStatus.CANCELLED: E.ORDER_CANCELLED,
    OrderStatus.IN_PREPARATION: E.IN_PREPARATION,
    OrderStatus.SHIPPED: E.SHIPPED,
    OrderStatus.DELIVERED: E.DELIVERED,
}

_ORDER_SUBJECTS = {
    E.ORDER_CREATED: "Recibimos tu pedido {number}",
    E.PAYMENT_APPROVED: "Pago aprobado: pedido {number}",
    E.PAYMENT_REJECTED: "Pago rechazado: pedido {number} cancelado",
    E.ORDER_CANCELLED: "Tu pedido {number} fue cancelado",
    E.IN_PREPARATION: "Tu pedido {number} está en preparación",
    E.SHIPPED: "Tu pedido {number} fue enviado",
    E.DELIVERED: "Tu pedido {number} fue entregado",
}


_STATUS_LABEL_BY_EVENT = {
    event: OrderStatus(status).label for status, event in _EVENT_BY_STATUS.items()
} | {E.PAYMENT_REJECTED: "Pago rechazado · Cancelado"}


def order_event_for(*, from_status: str, to_status: str) -> str | None:
    """Correo que corresponde a una transición, o None si no se envía ninguno.

    El rechazo del pago cancela el pedido en un segundo cambio (Pago rechazado -> Cancelado);
    el correo de rechazo ya informa la cancelación, así que ese segundo cambio no envía otro
    (AC-HU-47-2, AC-HU-49-2).
    """
    if from_status == OrderStatus.PAYMENT_REJECTED and to_status == OrderStatus.CANCELLED:
        return None
    return _EVENT_BY_STATUS.get(to_status)


def queue_order_email(*, order: Order, event: str) -> None:
    """Registra el correo de un pedido dentro de la transacción en curso y lo envía al confirmar.

    El registro nace en la misma transacción que el cambio de estado: si el envío falla o el
    proceso cae antes de enviarlo, el reintento programado lo encuentra. Por la unicidad
    (pedido, evento), procesar dos veces el mismo resultado no duplica el correo (AC-HU-47-3).
    """
    if not order.user.email:
        return
    log, created = NotificationLog.objects.get_or_create(
        order=order, event=event, defaults={"user": order.user}
    )
    if created:
        transaction.on_commit(lambda: _deliver(log.pk))


def _order_message(log: NotificationLog) -> EmailMultiAlternatives:
    order = log.order
    items = list(order.items.order_by("id"))
    base_url = settings.FRONTEND_BASE_URL.rstrip("/")
    context = {
        "event": log.event,
        "order": order,
        "items": items,
        # Estado del evento, no el actual: un reintento tardío no debe mostrar uno posterior.
        "status_label": _STATUS_LABEL_BY_EVENT[log.event],
        "name": order.user.first_name or "cliente",
        "order_url": f"{base_url}/pedidos/{order.order_number}",
        "catalog_url": f"{base_url}/",
        "cancelled_by_customer": _was_cancelled_by_customer(order),
    }
    message = EmailMultiAlternatives(
        subject=_ORDER_SUBJECTS[log.event].format(number=order.order_number),
        body=render_to_string("emails/order.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[log.user.email],
    )
    message.attach_alternative(render_to_string("emails/order.html", context), "text/html")
    return message


def _was_cancelled_by_customer(order: Order) -> bool:
    """El cliente canceló si la entrada de cancelación del historial la registró él mismo."""
    entry = (
        order.status_history.filter(to_status=OrderStatus.CANCELLED).order_by("-created_at").first()
    )
    return bool(entry and entry.changed_by_id == order.user_id)


def _build_message(log: NotificationLog) -> EmailMultiAlternatives:
    if log.event == E.WELCOME:
        return _welcome_message(log.user)
    return _order_message(log)


def _deliver(log_id: int) -> None:
    """Envía un correo pendiente o fallido. Nunca lanza: el resultado queda en el registro."""
    with transaction.atomic():
        # El bloqueo de fila evita que dos procesos envíen el mismo correo a la vez.
        log = (
            NotificationLog.objects.select_for_update(of=("self",))
            .select_related("user", "order")
            .get(pk=log_id)
        )
        if log.status not in (NotificationLog.Status.PENDING, NotificationLog.Status.FAILED):
            return
        log.attempts += 1
        log.last_attempt_at = timezone.now()
        try:
            _build_message(log).send(fail_silently=False)
        except Exception as exc:
            permanent = _is_permanent(exc)
            exhausted = log.attempts >= MAX_ATTEMPTS
            log.status = (
                NotificationLog.Status.UNDELIVERABLE
                if permanent or exhausted
                else NotificationLog.Status.FAILED
            )
            log.last_error = f"{type(exc).__name__}: {exc}"[:1000]
            logger.warning("No se pudo enviar el correo %s: %s", log.pk, log.last_error)
        else:
            log.status = NotificationLog.Status.SENT
            log.sent_at = log.last_attempt_at
            log.last_error = ""
        log.save()


def send_welcome_email(user: User) -> NotificationLog | None:
    """Envía el correo de bienvenida a un cliente una sola vez (HU-43).

    El envío se programa para después de confirmar la transacción. Un fallo no afecta a quien
    llama: queda en `notification_log` y `retry_failed_notifications` lo reintenta.
    """
    if not user.email:
        return None
    log, created = NotificationLog.objects.get_or_create(
        user=user, event=NotificationLog.Event.WELCOME
    )
    if created:
        transaction.on_commit(lambda: _deliver(log.pk))
    return log


def retry_failed_notifications() -> int:
    """Reintenta los correos fallidos con intentos disponibles. Devuelve cuántos reintentó."""
    cutoff = timezone.now() - RETRY_AFTER
    due = NotificationLog.objects.filter(
        Q(
            status=NotificationLog.Status.FAILED,
            attempts__lt=MAX_ATTEMPTS,
            last_attempt_at__lt=cutoff,
        )
        # Pendientes que nunca se intentaron (por ejemplo, el proceso cayó antes de enviar).
        | Q(status=NotificationLog.Status.PENDING, created_at__lt=cutoff)
    )
    ids = list(due.order_by("pk").values_list("pk", flat=True))
    for log_id in ids:
        _deliver(log_id)
    return len(ids)
