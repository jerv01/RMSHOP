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
    name = serializers.CharField(
        max_length=255,
        error_messages={
            "required": "Ingresa el nombre del producto.",
            "blank": "El nombre del producto no puede estar vacío.",
            "max_length": "El nombre no puede superar 255 caracteres.",
        },
    )
    description = serializers.CharField(
        error_messages={
            "required": "Ingresa la descripción del producto.",
            "blank": "La descripción no puede estar vacía.",
        },
    )
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        error_messages={
            "required": "Ingresa el precio en pesos colombianos.",
            "invalid": "Ingresa un precio válido en pesos colombianos.",
            "min_value": "El precio debe ser mayor a 0.",
            "max_decimal_places": "El precio en COP no admite centavos.",
        },
    )
    previous_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        required=False,
        allow_null=True,
        error_messages={
            "invalid": "Ingresa un precio anterior válido en pesos colombianos.",
            "min_value": "El precio anterior debe ser mayor a 0.",
            "max_decimal_places": "El precio anterior en COP no admite centavos.",
        },
    )
    material = serializers.CharField(
        max_length=120,
        error_messages={
            "required": "Ingresa el material del producto.",
            "blank": "El material no puede estar vacío.",
            "max_length": "El material no puede superar 120 caracteres.",
        },
    )
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
        error_messages={
            "required": "Selecciona una categoría.",
            "null": "Selecciona una categoría.",
            "incorrect_type": "Selecciona una categoría válida.",
            "does_not_exist": "La categoría seleccionada no existe.",
        },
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
            "material",
            "category",
            "status",
            "created_at",
            "updated_at",
            "warning",
        ]


class ProductUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=255,
        required=False,
        error_messages={
            "blank": "El nombre del producto no puede estar vacío.",
            "max_length": "El nombre no puede superar 255 caracteres.",
        },
    )
    description = serializers.CharField(
        required=False,
        error_messages={"blank": "La descripción no puede estar vacía."},
    )
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        required=False,
        error_messages={
            "invalid": "Ingresa un precio válido en pesos colombianos.",
            "min_value": "El precio debe ser mayor a 0.",
            "max_decimal_places": "El precio en COP no admite centavos.",
        },
    )
    previous_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=0,
        min_value=1,
        required=False,
        allow_null=True,
        error_messages={
            "invalid": "Ingresa un precio anterior válido en pesos colombianos.",
            "min_value": "El precio anterior debe ser mayor a 0.",
            "max_decimal_places": "El precio anterior en COP no admite centavos.",
        },
    )
    material = serializers.CharField(
        max_length=120,
        required=False,
        error_messages={
            "blank": "El material no puede estar vacío.",
            "max_length": "El material no puede superar 120 caracteres.",
        },
    )
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
        required=False,
        error_messages={
            "null": "Selecciona una categoría válida.",
            "incorrect_type": "Selecciona una categoría válida.",
            "does_not_exist": "La categoría seleccionada no existe.",
        },
    )
    status = serializers.ChoiceField(
        choices=ProductStatus.choices,
        required=False,
        error_messages={
            "invalid_choice": "Selecciona un estado válido (Borrador, Publicado o Archivado).",
        },
    )


class ProductImageSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()
    alt_text = serializers.SerializerMethodField()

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

    @extend_schema_field(serializers.CharField())
    def get_alt_text(self, obj: ProductImage) -> str:
        # AC-HU-61-2: respaldo al leer por si una fila quedó sin texto alternativo.
        cleaned = (obj.alt_text or "").strip()
        return cleaned or obj.product.name


class ProductImageUploadSerializer(serializers.Serializer):
    image = serializers.FileField(
        error_messages={
            "required": "Adjunta una fotografía del producto.",
            "invalid": "Adjunta un archivo de imagen válido.",
            "empty": "El archivo de imagen está vacío.",
        },
    )
    alt_text = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        error_messages={"max_length": "El texto alternativo no puede superar 255 caracteres."},
    )
    position = serializers.IntegerField(
        min_value=1,
        max_value=3,
        required=False,
        error_messages={
            "invalid": "La posición debe ser un número entero entre 1 y 3.",
            "min_value": "La posición debe estar entre 1 y 3.",
            "max_value": "La posición debe estar entre 1 y 3.",
        },
    )


class ProductImageUpdateSerializer(serializers.Serializer):
    alt_text = serializers.CharField(
        max_length=255,
        allow_blank=True,
        required=True,
        error_messages={
            "required": "Envía el texto alternativo de la fotografía.",
            "max_length": "El texto alternativo no puede superar 255 caracteres.",
        },
    )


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
    color = serializers.CharField(
        max_length=50,
        error_messages={
            "required": "Ingresa el color de la variante.",
            "blank": "El color no puede estar vacío.",
            "max_length": "El color no puede superar 50 caracteres.",
        },
    )
    size = serializers.CharField(
        max_length=20,
        error_messages={
            "required": "Ingresa la talla de la variante.",
            "blank": "La talla no puede estar vacía.",
            "max_length": "La talla no puede superar 20 caracteres.",
        },
    )
    stock_quantity = serializers.IntegerField(
        min_value=0,
        default=0,
        required=False,
        error_messages={
            "invalid": "El stock debe ser un número entero válido.",
            "min_value": "El stock no puede ser negativo.",
        },
    )


class ProductVariantBulkCreateSerializer(serializers.Serializer):
    colors = serializers.ListField(
        child=serializers.CharField(
            max_length=50,
            error_messages={"blank": "Cada color debe tener al menos un carácter."},
        ),
        min_length=1,
        error_messages={
            "required": "Debes especificar al menos un color.",
            "min_length": "Debes especificar al menos un color.",
        },
    )
    sizes = serializers.ListField(
        child=serializers.CharField(
            max_length=20,
            error_messages={"blank": "Cada talla debe tener al menos un carácter."},
        ),
        min_length=1,
        error_messages={
            "required": "Debes especificar al menos una talla.",
            "min_length": "Debes especificar al menos una talla.",
        },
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

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "price",
            "previous_price",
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
