from rest_framework import status

from apps.core.exceptions import ApiError, ServiceUnavailable


class ChatLimitReached(ApiError):
    """El cliente agotó su límite de mensajes del período (HU-51)."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "chat_limit_reached"
    default_detail = "Has alcanzado tu límite de uso."


class ChatbotNotConfigured(ServiceUnavailable):
    default_code = "chatbot_unavailable"
    default_detail = "El asistente no está disponible en este momento."


class ChatbotTimeout(Exception):
    """Se agotó el tiempo máximo de respuesta (NFR HU-52)."""
