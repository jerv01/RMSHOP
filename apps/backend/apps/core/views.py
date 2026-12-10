import hmac

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsRMAdmin

from .exceptions import build_error
from .models import get_site_config
from .serializers import AdminSiteConfigUpdateSerializer, SiteConfigSerializer
from .services import is_database_healthy, run_scheduled_tasks


class HealthView(APIView):
    """Estado de la API y de la base de datos. Público y sin Clerk."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        if is_database_healthy():
            return Response({"status": "ok", "database": "ok"})
        body = {"status": "error", "database": "error"}
        body |= build_error("service_unavailable", "La base de datos no responde.")
        return Response(body, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class ScheduledTasksView(APIView):
    """Ejecuta las tareas periódicas. Lo llama pg_cron cada minuto con X-Cron-Secret (HU-24)."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request):
        secret = settings.CRON_SECRET
        received = request.headers.get("X-Cron-Secret", "")
        if not secret or not hmac.compare_digest(secret.encode(), received.encode()):
            raise exceptions.PermissionDenied()
        return Response(run_scheduled_tasks())


class PublicSiteConfigView(APIView):
    """Configuración pública global del sitio (enlace de Instagram de RM, HU-64)."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(responses=SiteConfigSerializer, tags=["Core"])
    def get(self, request):
        config = get_site_config()
        return Response(
            SiteConfigSerializer(config).data,
            headers={"Cache-Control": "public, max-age=300"},
        )


class AdminSiteConfigView(APIView):
    """Consulta y actualización de la configuración pública del sitio por un admin (HU-64)."""

    permission_classes = [IsRMAdmin]

    @extend_schema(responses=SiteConfigSerializer, tags=["Admin Core"])
    def get(self, request):
        config = get_site_config()
        return Response(
            SiteConfigSerializer(config).data,
            headers={"Cache-Control": "no-store"},
        )

    @extend_schema(
        request=AdminSiteConfigUpdateSerializer,
        responses=SiteConfigSerializer,
        tags=["Admin Core"],
    )
    def patch(self, request):
        config = get_site_config()
        serializer = AdminSiteConfigUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        config.instagram_url = serializer.validated_data["instagram_url"]
        config.updated_by = request.user
        config.save()
        return Response(
            SiteConfigSerializer(config).data,
            headers={"Cache-Control": "no-store"},
        )
