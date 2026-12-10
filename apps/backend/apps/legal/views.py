from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsRMAdmin

from .models import LegalDocument, get_post_sale_contact
from .serializers import (
    AdminLegalDocumentSerializer,
    AdminLegalDocumentUpdateSerializer,
    AdminLegalOverviewSerializer,
    PostSaleContactSerializer,
    PostSaleContactUpdateSerializer,
    PublicLegalDocumentSerializer,
)

CANONICAL_SLUG_ORDER = (
    LegalDocument.Slug.DATA_POLICY,
    LegalDocument.Slug.TERMS,
    LegalDocument.Slug.WARRANTY,
)


class PublicLegalDocumentView(APIView):
    """Consulta pública de documentos legales vigentes (HU-55, HU-56, HU-57, HU-58)."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(responses=PublicLegalDocumentSerializer, tags=["Legal"])
    def get(self, request, slug: str):
        document = get_object_or_404(LegalDocument, slug=slug)
        context = {}
        if document.slug in LegalDocument.WHATSAPP_SLUGS:
            context["post_sale_contact"] = get_post_sale_contact()
        serializer = PublicLegalDocumentSerializer(document, context=context)
        return Response(serializer.data)


class AdminLegalOverviewView(APIView):
    """Obtiene los documentos legales y el contacto postventa para edición en panel admin."""

    permission_classes = [IsRMAdmin]

    @extend_schema(responses=AdminLegalOverviewSerializer, tags=["Admin Legal"])
    def get(self, request):
        by_slug = {doc.slug: doc for doc in LegalDocument.objects.all()}
        documents = [by_slug[slug] for slug in CANONICAL_SLUG_ORDER if slug in by_slug]
        extra = [doc for slug, doc in by_slug.items() if slug not in CANONICAL_SLUG_ORDER]
        contact = get_post_sale_contact()
        payload = AdminLegalOverviewSerializer(
            {"documents": documents + extra, "post_sale_contact": contact}
        ).data
        return Response(payload, headers={"Cache-Control": "no-store"})


class AdminLegalDocumentUpdateView(APIView):
    """Actualiza el título y/o contenido de un documento legal (refresca fecha de vigencia)."""

    permission_classes = [IsRMAdmin]

    @extend_schema(
        request=AdminLegalDocumentUpdateSerializer,
        responses=AdminLegalDocumentSerializer,
        tags=["Admin Legal"],
    )
    def patch(self, request, slug: str):
        document = get_object_or_404(LegalDocument, slug=slug)
        serializer = AdminLegalDocumentUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        if "title" in validated:
            document.title = validated["title"]
        if "content" in validated:
            document.content = validated["content"]
        document.updated_by = request.user
        document.save()

        return Response(
            AdminLegalDocumentSerializer(document).data,
            headers={"Cache-Control": "no-store"},
        )


class AdminPostSaleContactUpdateView(APIView):
    """Actualiza el número y mensaje prellenado de WhatsApp de postventa (HU-58)."""

    permission_classes = [IsRMAdmin]

    @extend_schema(
        request=PostSaleContactUpdateSerializer,
        responses=PostSaleContactSerializer,
        tags=["Admin Legal"],
    )
    def patch(self, request):
        contact = get_post_sale_contact()
        serializer = PostSaleContactUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        if "whatsapp_number" in validated:
            contact.whatsapp_number = validated["whatsapp_number"]
        if "whatsapp_message" in validated:
            contact.whatsapp_message = validated["whatsapp_message"]
        contact.updated_by = request.user
        contact.save()

        return Response(
            PostSaleContactSerializer(contact).data,
            headers={"Cache-Control": "no-store"},
        )
