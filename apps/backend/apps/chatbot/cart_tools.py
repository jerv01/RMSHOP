"""Herramientas del carrito y del checkout que el modelo puede llamar (HU-53, HU-53b, HU-54).

Las herramientas **no escriben** en la base de datos: validan la petición con las mismas reglas
del carrito (HU-13, HU-14, HU-15, HU-18) y registran la acción en el `ToolContext`. Las
acciones se aplican en `services` solo si la respuesta final del modelo es válida, así una
interpretación incorrecta o una respuesta vacía no cambian el carrito (AC-HU-53-4,
AC-HU-53b-4).

Todas trabajan sobre el carrito del cliente con sesión (`context.user`); ningún argumento del
modelo permite elegir otro cliente (AC-HU-53-5, AC-HU-53b-5). Ninguna recibe datos de pago.
"""

from typing import Any

from django.core.exceptions import ObjectDoesNotExist
from google.genai import types

from apps.cart.models import CartItem
from apps.cart.services import RESERVATION_DURATION_MINUTES, get_available_variant_stock
from apps.chatbot.tools import (
    CartAction,
    ToolContext,
    _available_stock,
    _clean_arg,
    _load_catalog,
    _price,
    _token_variants,
    _tokens,
    _variants,
    best_matches,
    normalize,
    variant_matches,
)

MAX_QUANTITY = 20
MAX_OPTIONS = 8

_NO_SESSION = {"error": "Se necesita una sesión de cliente para usar el carrito."}


def _quantity(value: Any, default: int | None = None) -> int | None:
    """Entero entre 1 y MAX_QUANTITY; cualquier otra cosa se rechaza."""
    if value in (None, "") and default is not None:
        return default
    try:
        number = int(float(value))
    except TypeError, ValueError:
        return None
    if number != float(value) or not 1 <= number <= MAX_QUANTITY:
        return None
    return number


def _reservation_active(item: CartItem) -> bool:
    try:
        return item.reservation.is_active()
    except ObjectDoesNotExist:
        return False


def _reservation_id(item: CartItem) -> int | None:
    try:
        return item.reservation.id
    except ObjectDoesNotExist:
        return None


def _cart_items(context: ToolContext) -> list[CartItem]:
    """Ítems del carrito del cliente con sesión, sin los que ya se pidió quitar."""
    removed = {action.item_id for action in context.actions if action.kind == "remove"}
    items = (
        CartItem.objects.filter(cart__user=context.user)
        .select_related("variant__product__category", "reservation")
        .order_by("id")
    )
    return [item for item in items if item.id not in removed]


def _item_info(context: ToolContext, item: CartItem) -> dict[str, Any]:
    product = item.variant.product
    unit_price = _price(product)
    context.known_amounts.update({unit_price, unit_price * item.quantity})
    return {
        "product": product.name,
        "color": item.variant.color,
        "size": item.variant.size,
        "quantity": item.quantity,
        "unit_price_cop": unit_price,
        "subtotal_cop": unit_price * item.quantity,
        "reservation": "activa" if _reservation_active(item) else "vencida",
    }


def _item_score(item: CartItem, tokens: list[str]) -> int:
    product = item.variant.product
    text = normalize(
        f"{product.name} {product.category.name} {item.variant.color} {item.variant.size}"
    )
    return sum(1 for token in tokens if any(form in text for form in _token_variants(token)))


def _resolve_cart_items(
    context: ToolContext, *, product: str, color: str, size: str
) -> tuple[list[CartItem], list[CartItem]]:
    """Ítems del carrito que coinciden con la descripción del cliente, y el carrito completo."""
    items = _cart_items(context)
    tokens = _tokens(product)
    matches = items
    if tokens:
        scored = [(score, item) for item in items if (score := _item_score(item, tokens)) > 0]
        best = max((score for score, _ in scored), default=0)
        matches = [item for score, item in scored if score == best]
    matches = [item for item in matches if variant_matches(item.variant, color=color, size=size)]
    return matches, items


def _ambiguous_items(context: ToolContext, matches: list[CartItem]) -> dict[str, Any]:
    return {
        "needs_clarification": True,
        "message": "Hay varios productos del carrito que coinciden: pregunta cuál.",
        "options": [_item_info(context, item) for item in matches[:MAX_OPTIONS]],
    }


def _not_in_cart(context: ToolContext, items: list[CartItem]) -> dict[str, Any]:
    return {
        "found": False,
        "message": "Ese producto no está en el carrito del cliente.",
        "cart": [_item_info(context, item) for item in items],
    }


def view_cart(*, context: ToolContext) -> dict[str, Any]:
    if context.user is None:
        return _NO_SESSION
    items = _cart_items(context)
    if not items:
        return {"empty": True, "items": []}
    infos = [_item_info(context, item) for item in items]
    total = sum(info["subtotal_cop"] for info in infos)
    context.known_amounts.add(total)
    return {"empty": False, "items": infos, "total_cop": total}


def add_to_cart(
    *,
    context: ToolContext,
    product: str = "",
    color: str = "",
    size: str = "",
    quantity: Any = 1,
) -> dict[str, Any]:
    """Valida agregar una variante (misma regla que HU-13) y deja la acción pendiente."""
    if context.user is None:
        return _NO_SESSION
    product, color, size = _clean_arg(product), _clean_arg(color), _clean_arg(size)
    amount = _quantity(quantity, default=1)
    if amount is None:
        return {"added": False, "message": f"La cantidad debe ser un entero de 1 a {MAX_QUANTITY}."}

    products = best_matches(_load_catalog(), product)
    if not products:
        return {
            "added": False,
            "found": False,
            "message": f"No existe un producto «{product}» en el catálogo de RM Shop.",
        }

    candidates = [
        (item, variant)
        for item in products
        for variant in _variants(item)
        if variant_matches(variant, color=color, size=size)
    ]
    if not candidates:
        return {
            "added": False,
            "requested_variant_exists": False,
            "message": "No existe esa combinación de color y talla. Ofrece las que sí existen.",
            "options": [
                {
                    "product": item.name,
                    "color": variant.color,
                    "size": variant.size,
                    "available_stock": _available_stock(variant),
                }
                for item in products
                for variant in _variants(item)
            ][:MAX_OPTIONS],
        }

    if len(candidates) > 1:
        missing = []
        if len({item.pk for item, _ in candidates}) > 1:
            missing.append("producto")
        if not color and len({variant.color for _, variant in candidates}) > 1:
            missing.append("color")
        if not size and len({variant.size for _, variant in candidates}) > 1:
            missing.append("talla")
        return {
            "added": False,
            "needs_clarification": True,
            "missing": missing or ["variante"],
            "message": "Falta información: pregunta lo que falta antes de agregar. No agregues.",
            "options": [
                {
                    "product": item.name,
                    "color": variant.color,
                    "size": variant.size,
                    "available_stock": _available_stock(variant),
                }
                for item, variant in candidates[:MAX_OPTIONS]
            ],
        }

    item, variant = candidates[0]
    context.known_amounts.add(_price(item))
    existing = (
        CartItem.objects.filter(cart__user=context.user, variant=variant)
        .select_related("reservation")
        .first()
    )
    in_cart = existing.quantity if existing and _reservation_active(existing) else 0
    available = get_available_variant_stock(
        variant, exclude_reservation_id=_reservation_id(existing) if existing else None
    )
    label = {"product": item.name, "color": variant.color, "size": variant.size}
    if available <= 0:
        return {"added": False, "status": "agotada", **label}
    if in_cart + amount > available:
        return {
            "added": False,
            "status": "stock_insuficiente",
            "max_additional": max(0, available - in_cart),
            "quantity_in_cart": in_cart,
            **label,
        }

    context.record(
        CartAction(
            kind="add",
            variant_id=variant.id,
            product_name=item.name,
            color=variant.color,
            size=variant.size,
            quantity=amount,
        )
    )
    return {
        "added": True,
        "quantity_added": amount,
        "quantity_in_cart": in_cart + amount,
        "reserved_minutes": RESERVATION_DURATION_MINUTES,
        **label,
    }


def update_cart_item(
    *,
    context: ToolContext,
    product: str = "",
    color: str = "",
    size: str = "",
    quantity: Any = None,
) -> dict[str, Any]:
    """Valida cambiar la cantidad de un ítem (misma regla que HU-15) y deja la acción pendiente."""
    if context.user is None:
        return _NO_SESSION
    product, color, size = _clean_arg(product), _clean_arg(color), _clean_arg(size)
    amount = _quantity(quantity)
    if amount is None:
        return {
            "updated": False,
            "message": (
                f"La cantidad debe ser un entero de 1 a {MAX_QUANTITY}. Para quitar el "
                "producto usa remove_cart_item."
            ),
        }

    matches, items = _resolve_cart_items(context, product=product, color=color, size=size)
    if not matches:
        return {"updated": False, **_not_in_cart(context, items)}
    if len(matches) > 1:
        return {"updated": False, **_ambiguous_items(context, matches)}

    item = matches[0]
    available = get_available_variant_stock(
        item.variant, exclude_reservation_id=_reservation_id(item)
    )
    label = {
        "product": item.variant.product.name,
        "color": item.variant.color,
        "size": item.variant.size,
    }
    if amount > available:
        return {
            "updated": False,
            "status": "stock_insuficiente",
            "max_available": available,
            "message": f"No se aplicó: el máximo disponible es {available}.",
            **label,
        }

    context.known_amounts.add(_price(item.variant.product) * amount)
    context.record(
        CartAction(
            kind="update",
            variant_id=item.variant_id,
            item_id=item.id,
            quantity=amount,
            product_name=label["product"],
            color=label["color"],
            size=label["size"],
        )
    )
    return {"updated": True, "new_quantity": amount, **label}


def remove_cart_item(
    *, context: ToolContext, product: str = "", color: str = "", size: str = ""
) -> dict[str, Any]:
    """Valida quitar un ítem (misma regla que HU-14) y deja la acción pendiente."""
    if context.user is None:
        return _NO_SESSION
    product, color, size = _clean_arg(product), _clean_arg(color), _clean_arg(size)
    if not product and not color and not size:
        return {"removed": False, "message": "Pregunta qué producto quiere quitar."}

    matches, items = _resolve_cart_items(context, product=product, color=color, size=size)
    if not matches:
        return {"removed": False, **_not_in_cart(context, items)}
    if len(matches) > 1:
        return {"removed": False, **_ambiguous_items(context, matches)}

    item = matches[0]
    context.record(
        CartAction(
            kind="remove",
            variant_id=item.variant_id,
            item_id=item.id,
            quantity=item.quantity,
            product_name=item.variant.product.name,
            color=item.variant.color,
            size=item.variant.size,
        )
    )
    return {
        "removed": True,
        "product": item.variant.product.name,
        "color": item.variant.color,
        "size": item.variant.size,
    }


def prepare_checkout(*, context: ToolContext) -> dict[str, Any]:
    """Deja el carrito listo para pagar en la pasarela, sin cobrar nada (HU-54).

    Las reservas vencidas se vuelven a verificar contra el stock actual (AC-HU-54-3).
    """
    if context.user is None:
        return _NO_SESSION
    context.checkout_ready = False
    items = _cart_items(context)
    pending_adds = [action for action in context.actions if action.kind == "add"]
    if not items and not pending_adds:
        return {
            "ready": False,
            "reason": "empty",
            "message": "El carrito no tiene productos: dilo e invita a agregar prendas.",
        }

    renewed, unavailable = [], []
    for item in items:
        if _reservation_active(item) or context.action_for(item.variant_id) is not None:
            continue
        available = get_available_variant_stock(
            item.variant, exclude_reservation_id=_reservation_id(item)
        )
        label = {
            "product": item.variant.product.name,
            "color": item.variant.color,
            "size": item.variant.size,
            "quantity": item.quantity,
        }
        if item.quantity <= available:
            renewed.append(label)
            context.record(
                CartAction(
                    kind="re_reserve",
                    variant_id=item.variant_id,
                    item_id=item.id,
                    quantity=item.quantity,
                    product_name=label["product"],
                    color=label["color"],
                    size=label["size"],
                ),
                replace=False,
            )
        else:
            unavailable.append({**label, "max_available": available})

    if unavailable:
        return {
            "ready": False,
            "reason": "reservation_expired_without_stock",
            "message": (
                "La reserva de estos productos venció y ya no hay stock suficiente. Avísale y "
                "pídele ajustar la cantidad o quitarlos antes de pagar."
            ),
            "items": unavailable,
            "renewed": renewed,
        }

    context.checkout_ready = True
    return {
        "ready": True,
        "renewed_after_expiration": renewed,
        "message": (
            "Carrito listo. El cliente paga él mismo con el botón «Ir al pago», que abre el "
            "resumen de compra. Tú no cobras ni pides datos de tarjeta."
        ),
    }


CART_TOOLS = {
    "view_cart": (
        lambda context, **kwargs: view_cart(context=context),
        set(),
    ),
    "add_to_cart": (
        lambda context, **kwargs: add_to_cart(context=context, **kwargs),
        {"product", "color", "size", "quantity"},
    ),
    "update_cart_item": (
        lambda context, **kwargs: update_cart_item(context=context, **kwargs),
        {"product", "color", "size", "quantity"},
    ),
    "remove_cart_item": (
        lambda context, **kwargs: remove_cart_item(context=context, **kwargs),
        {"product", "color", "size"},
    ),
    "prepare_checkout": (
        lambda context, **kwargs: prepare_checkout(context=context),
        set(),
    ),
}

_VARIANT_PROPERTIES = {
    "product": {"type": "string", "description": "Nombre o tipo de prenda, por ejemplo «buzo»."},
    "color": {"type": "string", "description": "Color, si el cliente lo dijo."},
    "size": {"type": "string", "description": "Talla, si el cliente la dijo."},
}

CART_FUNCTIONS = [
    types.FunctionDeclaration(
        name="view_cart",
        description="Muestra los productos del carrito del cliente con sesión.",
        parameters_json_schema={"type": "object", "properties": {}},
    ),
    types.FunctionDeclaration(
        name="add_to_cart",
        description=(
            "Agrega al carrito del cliente SOLO la prenda que pidió explícitamente. Pasa color "
            "y talla solo si el cliente los dijo; nunca los inventes. Si responde "
            "needs_clarification, pregunta lo que falta y no agregues nada."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                **_VARIANT_PROPERTIES,
                "quantity": {
                    "type": "integer",
                    "description": "Unidades a agregar (por defecto 1).",
                },
            },
            "required": ["product"],
        },
    ),
    types.FunctionDeclaration(
        name="update_cart_item",
        description=(
            "Cambia la cantidad de un producto que ya está en el carrito del cliente. Si "
            "responde needs_clarification, pregunta cuál y no cambies nada."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                **_VARIANT_PROPERTIES,
                "quantity": {"type": "integer", "description": "Cantidad final deseada."},
            },
            "required": ["product", "quantity"],
        },
    ),
    types.FunctionDeclaration(
        name="remove_cart_item",
        description=(
            "Quita del carrito del cliente el producto que pidió quitar. Si responde "
            "needs_clarification, pregunta cuál y no quites nada."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": _VARIANT_PROPERTIES,
            "required": ["product"],
        },
    ),
    types.FunctionDeclaration(
        name="prepare_checkout",
        description=(
            "Verifica el carrito del cliente para ir a pagar (vacío, reservas vencidas, "
            "stock). Úsala cuando quiera pagar o terminar la compra. No cobra: el pago lo hace "
            "el cliente en la pasarela con el botón «Ir al pago»."
        ),
        parameters_json_schema={"type": "object", "properties": {}},
    ),
]
