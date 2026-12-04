from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.chatbot.serializers import (
    ChatMessageInputSerializer,
    ChatReplySerializer,
    ChatUsageSerializer,
)
from apps.chatbot.services import answer_message, get_usage
from apps.users.permissions import IsCustomer


class ChatMessageView(APIView):
    """Envía un mensaje al asistente de RM Shop (HU-50, HU-51, HU-52).

    Requiere sesión: sin token o con la sesión vencida responde 401.
    """

    permission_classes = [IsCustomer]

    @extend_schema(
        summary="Enviar mensaje al chatbot",
        description=(
            "Responde preguntas sobre productos, tallas, colores y stock reales de RM Shop. "
            "Las preguntas ajenas a la tienda reciben un mensaje fijo. Cada respuesta válida "
            "descuenta del límite diario del cliente; las respuestas fallidas no. "
            "La conversación no se guarda en el servidor."
        ),
        request=ChatMessageInputSerializer,
        responses={200: ChatReplySerializer},
    )
    def post(self, request):
        serializer = ChatMessageInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = answer_message(
            user=request.user,
            message=serializer.validated_data["message"],
            history=serializer.validated_data["history"],
        )
        return Response(ChatReplySerializer(result).data)


class ChatUsageView(APIView):
    """Uso del chatbot del cliente en el día (HU-51)."""

    permission_classes = [IsCustomer]

    @extend_schema(
        summary="Consultar uso del chatbot",
        responses={200: ChatUsageSerializer},
    )
    def get(self, request):
        return Response(ChatUsageSerializer(get_usage(user=request.user)).data)
