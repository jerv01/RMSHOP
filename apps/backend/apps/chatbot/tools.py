"""Herramientas del catálogo que el modelo puede llamar (HU-52, HU-52b) y registro común.

Usan el mismo queryset que el catálogo público, así el stock informado coincide con el de la
tienda (descuenta las reservas vigentes). Ninguna recibe ni devuelve datos personales del
cliente (AC-HU-52-5) ni consulta su historial de compras (AC-HU-52b-5). Las herramientas del
carrito (HU-53, HU-53b, HU-54) están en `cart_tools`.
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
    # Pedidos de recomendación sin un tipo de prenda concreto (AC-HU-52b-3).
    "recomienda",
    "recomiendas",
    "recomiendame",
    "recomendacion",
    "recomendaciones",
    "sugiere",
    "sugieres",
    "sugiereme",
    "sugerencia",
    "sugerencias",
    "ropa",
    "prenda",
    "prendas",
    "bonito",
    "bonita",
    "lindo",
    "linda",
    "chevere",
    "nuevo",
    "nueva",
    "ponerme",
    "usar",
    "necesito",
    "muestrame",
    "ver",
}

# Necesidades de uso que el cliente describe sin nombrar la prenda (HU-52b): «algo para el
# frío» busca buzos y sacos. Solo amplía la búsqueda; el resultado sigue saliendo del catálogo.
_USE_SYNONYMS = {
    "frio": ("buzo", "saco", "chaqueta", "hoodie", "perchado"),
    "abrigo": ("buzo", "saco", "chaqueta", "hoodie", "perchado"),
    "abrigar": ("buzo", "saco", "chaqueta", "hoodie", "perchado"),
    "invierno": ("buzo", "saco", "chaqueta", "hoodie", "perchado"),
    "lluvia": ("buzo", "saco", "chaqueta"),
    "calor": ("camiseta", "top", "esqueleto", "short"),
    "verano": ("camiseta", "top", "esqueleto", "short"),
    "playa": ("camiseta", "top", "esqueleto", "short"),
}


def normalize(value: str) -> str:
    """Minúsculas, sin tildes y con espacios simples, para comparar sin importar la escritura."""
    decomposed = unicodedata.normalize("NFKD", str(value))
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_marks.casefold().split())


def _tokens(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", normalize(query))
    tokens: list[str] = []
    for word in words:
        if word in _STOPWORDS or len(word) <= 1:
            continue
        tokens.append(word)
        tokens.extend(synonym for synonym in _USE_SYNONYMS.get(word, ()) if synonym not in tokens)
    return tokens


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


def _rank_with_scores(products: list[Product], query: str) -> list[tuple[int, Product]]:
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
    return scored


def _rank(products: list[Product], query: str) -> list[Product]:
    return [product for _, product in _rank_with_scores(products, query)]


def best_matches(products: list[Product], query: str) -> list[Product]:
    """Solo los productos con la mejor puntuación: para acciones que exigen un producto exacto."""
    scored = _rank_with_scores(products, query)
    if not scored:
        return []
    best = scored[0][0]
    return [product for score, product in scored if score == best]


def variant_matches(variant: ProductVariant, *, color: str = "", size: str = "") -> bool:
    wanted_color, wanted_size = _color_stem(color), normalize(size)
    return (not wanted_color or wanted_color in normalize(variant.color)) and (
        not wanted_size or normalize(variant.size) == wanted_size
    )


def _filter_category(catalog: list[Product], category: str) -> list[Product]:
    if not category:
        return catalog
    wanted = normalize(category)
    return [
        product
        for product in catalog
        if any(
            form in normalize(f"{product.category.name} {product.category.slug}")
            for token in _tokens(wanted)
            for form in _token_variants(token)
        )
    ]


def _price(product: Product) -> int:
    return int(product.price)


@dataclass
class ProductCollector:
    """Acumula los productos que devolvieron las herramientas para mostrarlos como tarjetas.

    Las tarjetas salen solo de datos reales del catálogo, nunca del texto del modelo.
    """

    _items: dict[str, tuple[Product, list[ProductVariant]]] = field(default_factory=dict)
    # Precios de todo lo que devolvieron las herramientas: la respuesta no puede citar otros.
    prices: set[int] = field(default_factory=set)

    def add(self, product: Product, variants: list[ProductVariant], *, specific: bool) -> None:
        self.prices.add(_price(product))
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
                    "image_alt": image.alt_text if image else product.name,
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


@dataclass
class CartAction:
    """Cambio del carrito validado por una herramienta y pendiente de aplicar.

    Se aplica solo si la respuesta final del modelo es válida (AC-HU-53-4, AC-HU-53b-4).
    """

    kind: str  # add | update | remove | re_reserve
    variant_id: int
    product_name: str
    color: str
    size: str
    quantity: int
    item_id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "type": self.kind,
            "product_name": self.product_name,
            "color": self.color,
            "size": self.size,
            "quantity": self.quantity,
        }


@dataclass
class ToolContext:
    """Estado de una respuesta: cliente con sesión, tarjetas, acciones pendientes y avisos.

    El cliente sale siempre de la sesión de la petición, nunca de los argumentos del modelo
    (AC-HU-53-5, AC-HU-53b-5).
    """

    user: Any = None
    collector: ProductCollector = field(default_factory=ProductCollector)
    actions: list[CartAction] = field(default_factory=list)
    known_amounts: set[int] = field(default_factory=set)
    suggest_catalog: bool = False
    checkout_ready: bool = False

    def record(self, action: CartAction, *, replace: bool = True) -> None:
        """Una sola acción por variante y mensaje: la última reemplaza a la anterior."""
        current = self.action_for(action.variant_id)
        if current is not None:
            if not replace:
                return
            self.actions.remove(current)
        self.actions.append(action)

    def action_for(self, variant_id: int) -> CartAction | None:
        return next((item for item in self.actions if item.variant_id == variant_id), None)

    def amounts(self) -> set[int]:
        return self.known_amounts | self.collector.prices


def search_products(
    *, collector: ProductCollector, query: str = "", category: str = ""
) -> dict[str, Any]:
    query, category = _clean_arg(query), _clean_arg(category)
    catalog = _filter_category(_load_catalog(), category)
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

    candidates = []
    for item in matches:
        variants = _variants(item)
        selected = [
            variant for variant in variants if variant_matches(variant, color=color, size=size)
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


def recommend_products(
    *,
    context: ToolContext,
    query: str = "",
    size: str = "",
    color: str = "",
    category: str = "",
) -> dict[str, Any]:
    """Sugiere prendas con stock según lo que pide el cliente (HU-52b).

    Solo devuelve variantes con stock disponible que cumplan talla y color (AC-HU-52b-1).
    Criterio (P-14 sin definir): relevancia frente a la petición y, a igualdad, más stock.
    No usa el historial de compras del cliente (AC-HU-52b-5).
    """
    query, size, color = _clean_arg(query), _clean_arg(size), _clean_arg(color)
    category = _clean_arg(category)
    if not _tokens(query) and not category and not color and not size:
        context.suggest_catalog = True
        return {
            "found": False,
            "vague": True,
            "message": (
                "La petición es muy general. Pregunta qué tipo de prenda, talla o color busca, "
                "o invita a navegar el catálogo."
            ),
        }

    catalog = _filter_category(_load_catalog(), category)
    scored = _rank_with_scores(catalog, query) if _tokens(query) else [(0, p) for p in catalog]

    candidates = []
    for score, product in scored:
        available = [
            variant
            for variant in _variants(product)
            if _available_stock(variant) > 0 and variant_matches(variant, color=color, size=size)
        ]
        if available:
            total = sum(_available_stock(variant) for variant in available)
            candidates.append((score, total, product, available))
    candidates.sort(key=lambda item: (-item[0], -item[1]))
    candidates = candidates[:MAX_CARD_PRODUCTS]

    if not candidates:
        context.suggest_catalog = True
        return {
            "found": False,
            "message": (
                "No hay prendas de RM Shop con stock que coincidan con lo que busca. "
                "Dilo e invita a navegar el catálogo."
            ),
        }

    results = []
    for _, _, product, available in candidates:
        context.collector.add(product, available, specific=True)
        results.append(
            {
                "slug": product.slug,
                "name": product.name,
                "category": product.category.name,
                "price_cop": _price(product),
                "material": product.material,
                "available_variants": [
                    {
                        "color": variant.color,
                        "size": variant.size,
                        "available_stock": _available_stock(variant),
                    }
                    for variant in available
                ],
            }
        )
    return {"found": True, "products": results}


_CATALOG_TOOLS = {
    "search_products": (
        lambda context, **kwargs: search_products(collector=context.collector, **kwargs),
        {"query", "category"},
    ),
    "get_availability": (
        lambda context, **kwargs: get_availability(collector=context.collector, **kwargs),
        {"product", "color", "size"},
    ),
    "recommend_products": (
        lambda context, **kwargs: recommend_products(context=context, **kwargs),
        {"query", "size", "color", "category"},
    ),
}


def _registry() -> dict:
    # Importación diferida: `cart_tools` reutiliza las utilidades de este módulo.
    from apps.chatbot import cart_tools

    return _CATALOG_TOOLS | cart_tools.CART_TOOLS


def execute(
    name: str,
    args: dict[str, Any],
    *,
    context: ToolContext | None = None,
    collector: ProductCollector | None = None,
) -> dict[str, Any]:
    """Ejecuta una herramienta por nombre. Un nombre desconocido no ejecuta nada.

    Solo pasan los argumentos permitidos de cada herramienta: el modelo no puede elegir a qué
    cliente afecta una acción.
    """
    if context is None:
        context = ToolContext(collector=collector or ProductCollector())
    entry = _registry().get(name)
    if entry is None:
        return {"error": f"La herramienta {name} no existe."}
    tool, allowed = entry
    kwargs = {key: value for key, value in (args or {}).items() if key in allowed}
    return tool(context, **kwargs)


CATALOG_FUNCTIONS = [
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
    types.FunctionDeclaration(
        name="recommend_products",
        description=(
            "Recomienda prendas de RM Shop CON STOCK según lo que busca el cliente. Traduce "
            "la necesidad a tipos de prenda (frío → buzo saco; calor → camiseta top) en "
            "query y pasa la talla y el color si los dijo. Devuelve solo variantes "
            "disponibles; si no hay, indica que no hay opciones o que la petición es vaga."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Tipo de prenda o necesidad, por ejemplo «buzo saco frío».",
                },
                "size": {"type": "string", "description": "Talla opcional, por ejemplo «S»."},
                "color": {"type": "string", "description": "Color opcional."},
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
]
