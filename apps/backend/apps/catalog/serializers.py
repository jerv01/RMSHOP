from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.catalog.models import (
    Category,
    Product,
    ProductImage,
    ProductStatus,
    ProductVariant,
)


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug"]


class ProductCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField()
    price = serializers.DecimalField(max_digits=12, decimal_places=0, min_value=1)
    previous_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        required=False,
        allow_null=True,
    )
    on_sale = serializers.BooleanField(required=False, default=False)
    material = serializers.CharField(max_length=120)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
        error_messages={"does_not_exist": "La categoría seleccionada no existe."},
    )


class ProductDetailSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    warning = serializers.CharField(read_only=True, required=False, allow_null=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "price",
            "previous_price",
            "on_sale",
            "material",
            "category",
            "status",
            "created_at",
            "updated_at",
            "warning",
        ]


class ProductUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False)
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        required=False,
    )
    previous_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        required=False,
        allow_null=True,
    )
    on_sale = serializers.BooleanField(required=False)
    material = serializers.CharField(max_length=120, required=False)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
        required=False,
        error_messages={"does_not_exist": "La categoría seleccionada no existe."},
    )
    status = serializers.ChoiceField(choices=ProductStatus.choices, required=False)


class ProductImageSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = [
            "id",
            "product_id",
            "image_url",
            "alt_text",
            "position",
            "created_at",
        ]

    def get_image_url(self, obj: ProductImage) -> str | None:
        if obj.image:
            return obj.image.url
        return None


class ProductImageUploadSerializer(serializers.Serializer):
    image = serializers.FileField()
    alt_text = serializers.CharField(max_length=255, required=False, allow_blank=True)
    position = serializers.IntegerField(min_value=1, max_value=3, required=False)


class ProductImageReorderSerializer(serializers.Serializer):
    image_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        max_length=3,
    )


class ProductVariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "product_id",
            "color",
            "size",
            "stock_quantity",
            "created_at",
            "updated_at",
        ]


class ProductVariantCreateSerializer(serializers.Serializer):
    color = serializers.CharField(max_length=50)
    size = serializers.CharField(max_length=20)
    stock_quantity = serializers.IntegerField(min_value=0, default=0, required=False)


class ProductVariantBulkCreateSerializer(serializers.Serializer):
    colors = serializers.ListField(
        child=serializers.CharField(max_length=50),
        min_length=1,
    )
    sizes = serializers.ListField(
        child=serializers.CharField(max_length=20),
        min_length=1,
    )


class PublicProductVariantSerializer(serializers.ModelSerializer):
    """Variante de producto para catálogo público con stock disponible en tiempo real (HU-17)."""

    stock_quantity = serializers.SerializerMethodField()
    available_quantity = serializers.SerializerMethodField()
    is_available = serializers.SerializerMethodField()

    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "product_id",
            "color",
            "size",
            "stock_quantity",
            "available_quantity",
            "is_available",
            "created_at",
            "updated_at",
        ]

    def _get_available_stock(self, obj: ProductVariant) -> int:
        if hasattr(obj, "available_stock"):
            return max(0, obj.available_stock)
        from apps.cart.services import get_available_variant_stock

        return get_available_variant_stock(obj)

    @extend_schema_field(serializers.IntegerField())
    def get_stock_quantity(self, obj: ProductVariant) -> int:
        return self._get_available_stock(obj)

    @extend_schema_field(serializers.IntegerField())
    def get_available_quantity(self, obj: ProductVariant) -> int:
        return self._get_available_stock(obj)

    @extend_schema_field(serializers.BooleanField())
    def get_is_available(self, obj: ProductVariant) -> bool:
        return self._get_available_stock(obj) > 0


class PublicProductSerializer(serializers.ModelSerializer):
    """Producto publicado para el catálogo público y su ficha de detalle (HU-1, HU-2, HU-3)."""

    category = CategorySerializer(read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    variants = PublicProductVariantSerializer(many=True, read_only=True)
    in_stock = serializers.SerializerMethodField()
    previous_price = serializers.SerializerMethodField()
    on_sale = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "price",
            "previous_price",
            "on_sale",
            "material",
            "category",
            "status",
            "images",
            "variants",
            "in_stock",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(serializers.BooleanField())
    def get_on_sale(self, obj: Product) -> bool:
        """Oferta efectiva: `on_sale` activo y `previous_price > price` (HU-6)."""
        return obj.has_active_offer

    @extend_schema_field(serializers.DecimalField(max_digits=12, decimal_places=0, allow_null=True))
    def get_previous_price(self, obj: Product) -> str | None:
        """Solo se expone el precio anterior cuando la oferta está activa (AC-HU-6-2, AC-HU-6-3)."""
        if not obj.has_active_offer:
            return None
        return str(obj.previous_price.quantize(Decimal("1")))

    @extend_schema_field(serializers.BooleanField())
    def get_in_stock(self, obj: Product) -> bool:
        from apps.cart.services import get_available_variant_stock

        return any(
            (
                getattr(variant, "available_stock", None)
                if hasattr(variant, "available_stock")
                else get_available_variant_stock(variant)
            )
            > 0
            for variant in obj.variants.all()
        )
