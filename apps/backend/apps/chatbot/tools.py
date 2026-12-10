"""Herramientas de solo lectura del catálogo que el modelo puede llamar (HU-52).

Usan el mismo queryset que el catálogo público, así el stock informado coincide con el de la
tienda (descuenta las reservas vigentes). Ninguna recibe ni devuelve datos del cliente
(AC-HU-52-5).
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from google.genai import types

from apps.catalog.models import Product, ProductVariant
from apps.catalog.selectors import published_products_queryset

MAX_SEARCH_RESULTS = 5
MAX_CARD_PRODUCTS = 3
MAX_ARG_LENGTH = 100

# Palabras que no ayudan a identificar una prenda.
_STOPWORDS = {
    "a",
    "al",
    "algo",
    "alguna",
    "alguno",
    "busco",
    "color",
    "colores",
    "con",
    "cual",
    "cuales",
    "de",
    "del",
    "el",
    "en",
    "es",
    "esta",
    "estan",
    "hay",
    "la",
    "las",
    "lo",
    "los",
    "me",
    "mi",
    "para",
    "por",
    "que",
    "quiero",
    "se",
    "si",
    "stock",
    "su",
    "talla",
    "tallas",
    "tenga",
    "tiene",
    "tienen",
    "tienes",
    "un",
    "una",
    "unas",
    "uno",
    "unos",
    "y",
    "disponible",
    "disponibles",
    "disponibilidad",
    "rm",
    "shop",
    "precio",
    "cuesta",
    "vale",
}


def normalize(value: str) -> str:
    """Minúsculas, sin tildes y con espacios simples, para comparar sin importar la escritura."""
    decomposed = unicodedata.normalize("NFKD", str(value))
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_marks.casefold().split())


def _tokens(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", normalize(query))
    return [word for word in words if word not in _STOPWORDS and len(word) > 1]


def _token_variants(token: str) -> set[str]:
    """Singular aproximado: «buzos» también busca «buzo» y «pantalones» busca «pantalon»."""
    forms = {token}
    if len(token) > 4 and token.endswith("es"):
        forms.add(token[:-2])
    if len(token) > 3 and token.endswith("s"):
        forms.add(token[:-1])
    return forms


def _color_stem(value: str) -> str:
    """Raíz del color sin género ni plural: «negras», «negra» y «Negro» comparten «negr»."""
    stem = normalize(value)
    if len(stem) > 3 and stem.endswith("s"):
        stem = stem[:-1]
    if len(stem) > 3 and stem[-1] in "ao":
        stem = stem[:-1]
    return stem


def _clean_arg(value: Any) -> str:
    return str(value or "").strip()[:MAX_ARG_LENGTH]


def _load_catalog() -> list[Product]:
    return list(published_products_queryset())


def _variants(product: Product) -> list[ProductVariant]:
    return sorted(product.variants.all(), key=lambda variant: (variant.color, variant.size))


def _available_stock(variant: ProductVariant) -> int:
    return max(0, int(getattr(variant, "available_stock", variant.stock_quantity)))


def _score(product: Product, tokens: list[str]) -> int:
    name = normalize(product.name)
    rest = normalize(
        " ".join(
            [
                product.description,
                product.category.name,
                product.material,
                *(f"{variant.color} {variant.size}" for variant in product.variants.all()),
            ]
        )
    )
    score = 0
    for token in tokens:
        forms = _token_variants(token)
        if any(form in name for form in forms):
            score += 3
        elif any(form in rest for form in forms):
            score += 1
    return score


def _rank(products: list[Product], query: str) -> list[Product]:
    tokens = _tokens(query)
    if not tokens:
        return []
    scored = [(score, product) for product in products if (score := _score(product, tokens)) > 0]
    if not scored:
        return []
    best = max(score for score, _ in scored)
    # Se descartan coincidencias débiles frente a la mejor (por ejemplo, solo por el color).
    threshold = 3 if best >= 3 else 1
    scored = [item for item in scored if item[0] >= threshold]
    scored.sort(key=lambda item: -item[0])
    return [product for _, product in scored]


def _price(product: Product) -> int:
    return int(product.price)


@dataclass
class ProductCollector:
    """Acumula los productos que devolvieron las herramientas para mostrarlos como tarjetas.

    Las tarjetas salen solo de datos reales del catálogo, nunca del texto del modelo.
    """

    _items: dict[str, tuple[Product, list[ProductVariant]]] = field(default_factory=dict)

    def add(self, product: Product, variants: list[ProductVariant], *, specific: bool) -> None:
        # Una consulta de disponibilidad (más específica) reemplaza a una búsqueda general.
        if specific or product.slug not in self._items:
            self._items[product.slug] = (product, variants)

    def as_cards(self) -> list[dict]:
        cards = []
        for product, variants in list(self._items.values())[-MAX_CARD_PRODUCTS:]:
            images = sorted(product.images.all(), key=lambda image: image.position)
            image = images[0] if images else None
            cards.append(
                {
                    "slug": product.slug,
                    "name": product.name,
                    "price": str(product.price),
                    "image_url": image.image.url if image and image.image else None,
                    "image_alt": ((image.alt_text or "").strip() if image else "") or product.name,
                    "variants": [
                        {
                            "id": variant.id,
                            "color": variant.color,
                            "size": variant.size,
                            "available_stock": _available_stock(variant),
                        }
                        for variant in variants
                    ],
                }
            )
        return cards


def search_products(
    *, collector: ProductCollector, query: str = "", category: str = ""
) -> dict[str, Any]:
    query, category = _clean_arg(query), _clean_arg(category)
    catalog = _load_catalog()
    if category:
        wanted = normalize(category)
        catalog = [
            product
            for product in catalog
            if any(
                form in normalize(f"{product.category.name} {product.category.slug}")
                for token in _tokens(wanted)
                for form in _token_variants(token)
            )
        ]
    matches = _rank(catalog, query) if query else catalog
    matches = matches[:MAX_SEARCH_RESULTS]
    if not matches:
        return {"found": False, "message": "No hay productos de RM Shop que coincidan."}

    results = []
    for product in matches:
        variants = _variants(product)
        collector.add(product, variants, specific=False)
        results.append(
            {
                "slug": product.slug,
                "name": product.name,
                "category": product.category.name,
                "price_cop": _price(product),
                "material": product.material,
                "colors": sorted({variant.color for variant in variants}),
                "sizes": sorted({variant.size for variant in variants}),
                "in_stock": any(_available_stock(variant) > 0 for variant in variants),
            }
        )
    return {"found": True, "products": results}


def get_availability(
    *, collector: ProductCollector, product: str = "", color: str = "", size: str = ""
) -> dict[str, Any]:
    product_query, color, size = _clean_arg(product), _clean_arg(color), _clean_arg(size)
    matches = _rank(_load_catalog(), product_query)[:MAX_CARD_PRODUCTS]
    if not matches:
        return {
            "found": False,
            "message": f"No existe un producto «{product_query}» en el catálogo de RM Shop.",
        }

    wanted_color, wanted_size = _color_stem(color), normalize(size)
    candidates = []
    for item in matches:
        variants = _variants(item)
        selected = [
            variant
            for variant in variants
            if (not wanted_color or wanted_color in normalize(variant.color))
            and (not wanted_size or normalize(variant.size) == wanted_size)
        ]
        candidates.append((item, variants, selected))

    # Si algún producto tiene la variante pedida, los que no la tienen sobran (por ejemplo, la
    # camiseta blanca cuando se pregunta por la negra).
    if any(selected for _, _, selected in candidates):
        candidates = [candidate for candidate in candidates if candidate[2]]

    results = []
    for item, variants, selected in candidates:
        collector.add(item, selected or variants, specific=bool(selected))
        results.append(
            {
                "slug": item.slug,
                "name": item.name,
                "price_cop": _price(item),
                "requested_variant_exists": bool(selected),
                "variants": [
                    {
                        "color": variant.color,
                        "size": variant.size,
                        "available_stock": _available_stock(variant),
                        "status": "disponible" if _available_stock(variant) > 0 else "agotada",
                    }
                    for variant in selected
                ],
                "colors_offered": sorted({variant.color for variant in variants}),
                "sizes_offered": sorted({variant.size for variant in variants}),
            }
        )
    return {"found": True, "products": results}


_TOOLS = {
    "search_products": search_products,
    "get_availability": get_availability,
}


def execute(name: str, args: dict[str, Any], *, collector: ProductCollector) -> dict[str, Any]:
    """Ejecuta una herramienta por nombre. Un nombre desconocido no ejecuta nada."""
    tool = _TOOLS.get(name)
    if tool is None:
        return {"error": f"La herramienta {name} no existe."}
    allowed = {
        "search_products": {"query", "category"},
        "get_availability": {"product", "color", "size"},
    }
    kwargs = {key: value for key, value in (args or {}).items() if key in allowed[name]}
    return tool(collector=collector, **kwargs)


TOOL_DECLARATIONS = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="search_products",
                description=(
                    "Busca prendas publicadas en el catálogo de RM Shop por palabras clave "
                    "(tipo de prenda, nombre, material o color) y opcionalmente por categoría. "
                    "Devuelve nombre, precio en COP, colores, tallas y si hay stock."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Palabras clave, por ejemplo «buzo» o «jean azul».",
                        },
                        "category": {
                            "type": "string",
                            "description": (
                                "Categoría opcional: Camisetas y tops, Buzos y sacos, "
                                "Pantalones y jeans o Conjuntos."
                            ),
                        },
                    },
                    "required": ["query"],
                },
            ),
            types.FunctionDeclaration(
                name="get_availability",
                description=(
                    "Consulta el stock disponible real de una prenda de RM Shop, opcionalmente "
                    "filtrando por color y talla. Úsala para responder si hay o no una variante."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "product": {
                            "type": "string",
                            "description": "Nombre o tipo de prenda, por ejemplo «buzo».",
                        },
                        "color": {
                            "type": "string",
                            "description": "Color opcional, por ejemplo «negro».",
                        },
                        "size": {
                            "type": "string",
                            "description": "Talla opcional, por ejemplo «M».",
                        },
                    },
                    "required": ["product"],
                },
            ),
        ]
    )
]
