from django.db.models import F, Prefetch, Q, QuerySet, Sum
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from apps.catalog.models import Product, ProductStatus, ProductVariant


def published_products_queryset() -> QuerySet[Product]:
    """Retorna únicamente productos publicados que tienen al menos una variante (HU-1).

    Calcula el stock disponible al vuelo descontando reservas activas (HU-17). Lo comparten
    el catálogo público y el chatbot (HU-52), así ambos informan el mismo stock.
    """
    now = timezone.now()
    active_reserved_expr = Coalesce(
        Sum(
            "reservations__quantity",
            filter=Q(reservations__expires_at__gt=now),
        ),
        0,
    )
    variants_qs = ProductVariant.objects.annotate(
        _active_reserved=active_reserved_expr,
        available_stock=Greatest(0, F("stock_quantity") - F("_active_reserved")),
    )

    return (
        Product.objects.filter(
            status=ProductStatus.PUBLISHED,
            variants__isnull=False,
        )
        .select_related("category")
        .prefetch_related(
            "images",
            Prefetch("variants", queryset=variants_qs),
        )
        .distinct()
        .order_by("-created_at", "-id")
    )
