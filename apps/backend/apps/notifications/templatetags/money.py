from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def cop(value) -> str:
    """Pesos colombianos sin decimales, igual que en la tienda: 105000 -> "$ 105.000"."""
    amount = int(Decimal(value or 0))
    return f"$ {amount:,}".replace(",", ".")
