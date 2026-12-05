from django.conf import settings
from django.db import models


class ChatUsage(models.Model):
    """Contador de mensajes del chatbot por cliente y por día local (HU-51).

    Solo guarda la cantidad de uso: nunca el contenido de los mensajes (AC-HU-51-5).
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_usage",
    )
    period_start = models.DateField()
    message_count = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "chat_usage"
        verbose_name = "Uso del chatbot"
        verbose_name_plural = "Uso del chatbot"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "period_start"],
                name="unique_chat_usage_user_period",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} · {self.period_start}: {self.message_count}"
