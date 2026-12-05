from django.db import models


class NotificationLog(models.Model):
    """Registro de cada correo transaccional: evita duplicados y permite reintentar los fallidos.

    Los correos de cuenta (HU-43) son únicos por (usuario, evento); los de pedido (HU-46 a HU-49)
    son únicos por (pedido, evento), así un cambio de estado genera a lo sumo un correo
    (docs/arquitectura.md, sección 7.3). Nunca guarda el contenido del correo.
    """

    class Event(models.TextChoices):
        WELCOME = "welcome", "Bienvenida"
        ORDER_CREATED = "order_created", "Pedido creado"
        PAYMENT_APPROVED = "payment_approved", "Pago aprobado"
        PAYMENT_REJECTED = "payment_rejected", "Pago rechazado y pedido cancelado"
        ORDER_CANCELLED = "order_cancelled", "Pedido cancelado"
        IN_PREPARATION = "in_preparation", "Pedido en preparación"
        SHIPPED = "shipped", "Pedido enviado"
        DELIVERED = "delivered", "Pedido entregado"

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        SENT = "sent", "Enviado"
        FAILED = "failed", "Fallido (se reintenta)"
        UNDELIVERABLE = "undeliverable", "No entregable (no se reintenta)"

    user = models.ForeignKey("users.User", on_delete=models.CASCADE, related_name="+")
    order = models.ForeignKey(
        "orders.Order", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    event = models.CharField(max_length=30, choices=Event)
    status = models.CharField(max_length=20, choices=Status, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notification_log"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "event"],
                condition=models.Q(order__isnull=True),
                name="unique_user_event",
            ),
            models.UniqueConstraint(
                fields=["order", "event"],
                condition=models.Q(order__isnull=False),
                name="unique_order_event",
            ),
        ]

    def __str__(self):
        return f"{self.event} -> {self.user_id}: {self.status}"
