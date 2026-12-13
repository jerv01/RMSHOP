from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.utils import timezone
from google.genai import types

from apps.cart.models import Cart, CartItem, StockReservation
from apps.catalog.models import Category, Product, ProductStatus, ProductVariant
from apps.chatbot.gemini import FunctionCallRequest, ModelTurn
from apps.users.clerk import ClerkClaims
from apps.users.tests.factories import UserFactory

URL = "/api/v1/chat/messages"
USAGE_URL = "/api/v1/chat/usage"
AUTH = {"HTTP_AUTHORIZATION": "Bearer token-simulado"}

# Datos personales que nunca deben llegar al modelo (AC-HU-52-5).
PRIVATE_EMAIL = "valeria.privada@example.com"
PRIVATE_FIRST_NAME = "Valeriaprivada"
PRIVATE_LAST_NAME = "Apellidosecreto"


def make_claims(**overrides):
    values = {
        "sub": "user_chat",
        "email": PRIVATE_EMAIL,
        "first_name": PRIVATE_FIRST_NAME,
        "last_name": PRIVATE_LAST_NAME,
    }
    return ClerkClaims(**(values | overrides))


def text_turn(text: str) -> ModelTurn:
    return ModelTurn(
        text=text,
        raw_content=types.Content(role="model", parts=[types.Part.from_text(text=text)]),
    )


def call_turn(name: str, **args) -> ModelTurn:
    return ModelTurn(
        function_calls=[FunctionCallRequest(name=name, args=args, id=f"call-{name}")],
        raw_content=types.Content(
            role="model",
            parts=[types.Part(function_call=types.FunctionCall(name=name, args=args))],
        ),
    )


class FakeGemini:
    """Sustituye a `apps.chatbot.gemini.generate`: entrega turnos en orden y guarda lo recibido."""

    def __init__(self):
        self.turns: list = []
        self.calls: list[dict] = []

    def queue(self, *turns):
        self.turns.extend(turns)

    def __call__(self, contents, *, system_instruction, tools, timeout_seconds):
        self.calls.append(
            {
                "contents": list(contents),
                "system_instruction": system_instruction,
                "timeout_seconds": timeout_seconds,
            }
        )
        turn = self.turns.pop(0) if self.turns else text_turn("Respuesta por defecto.")
        if isinstance(turn, Exception):
            raise turn
        return turn

    def sent_text(self) -> str:
        """Todo el texto enviado al modelo en todas las llamadas."""
        chunks = []
        for call in self.calls:
            chunks.append(call["system_instruction"])
            for content in call["contents"]:
                chunks.append(content.model_dump_json())
        return "\n".join(chunks)


@pytest.fixture(autouse=True)
def chatbot_settings(settings):
    settings.GEMINI_API_KEY = "clave-de-prueba"
    settings.CHATBOT_DAILY_LIMIT = 20
    settings.GEMINI_TIMEOUT_SECONDS = 10


@pytest.fixture
def verify_token():
    with patch("apps.users.authentication.verify_session_token") as mock:
        mock.return_value = make_claims()
        yield mock


@pytest.fixture
def fake_gemini():
    fake = FakeGemini()
    with patch("apps.chatbot.gemini.generate", fake):
        yield fake


@pytest.fixture
def catalog(db):
    """Buzo negro M con stock, negro L agotado, gris M reservado por completo y un borrador."""
    buzos = Category.objects.get(slug="buzos-sacos")
    camisetas = Category.objects.get(slug="camisetas-tops")

    buzo = Product.objects.create(
        name="Buzo Oversize RM",
        slug="buzo-oversize-rm",
        description="Buzo perchado de corte amplio.",
        price=Decimal("150000"),
        material="Algodón perchado",
        category=buzos,
        status=ProductStatus.PUBLISHED,
    )
    negro_m = ProductVariant.objects.create(product=buzo, color="Negro", size="M", stock_quantity=3)
    negro_l = ProductVariant.objects.create(product=buzo, color="Negro", size="L", stock_quantity=0)
    gris_m = ProductVariant.objects.create(product=buzo, color="Gris", size="M", stock_quantity=1)

    # Toda la unidad gris M está reservada en el carrito de otra persona: disponible 0.
    other = UserFactory()
    item = CartItem.objects.create(cart=Cart.objects.create(user=other), variant=gris_m, quantity=1)
    StockReservation.objects.create(
        cart_item=item,
        variant=gris_m,
        quantity=1,
        expires_at=timezone.now() + timedelta(minutes=15),
    )

    camiseta = Product.objects.create(
        name="Camiseta Básica Algodón",
        slug="camiseta-basica",
        description="Camiseta de algodón peinado.",
        price=Decimal("60000"),
        material="Algodón",
        category=camisetas,
        status=ProductStatus.PUBLISHED,
    )
    blanca_s = ProductVariant.objects.create(
        product=camiseta, color="Blanco", size="S", stock_quantity=5
    )

    borrador = Product.objects.create(
        name="Chaqueta Borrador",
        slug="chaqueta-borrador",
        description="Aún no publicada.",
        price=Decimal("200000"),
        material="Poliéster",
        category=buzos,
        status=ProductStatus.DRAFT,
    )
    ProductVariant.objects.create(product=borrador, color="Negro", size="M", stock_quantity=9)

    return {
        "buzo": buzo,
        "negro_m": negro_m,
        "negro_l": negro_l,
        "gris_m": gris_m,
        "camiseta": camiseta,
        "blanca_s": blanca_s,
    }


@pytest.fixture
def customer(db):
    """El cliente de `verify_token` (mismo clerk_user_id), creado antes de la petición."""
    return UserFactory(
        clerk_user_id="user_chat",
        email=PRIVATE_EMAIL,
        first_name=PRIVATE_FIRST_NAME,
        last_name=PRIVATE_LAST_NAME,
    )


def put_in_cart(user, variant, quantity=1, *, minutes=15):
    """Ítem en el carrito con su reserva; `minutes` negativo deja la reserva vencida."""
    cart, _ = Cart.objects.get_or_create(user=user)
    item = CartItem.objects.create(cart=cart, variant=variant, quantity=quantity)
    StockReservation.objects.create(
        cart_item=item,
        variant=variant,
        quantity=quantity,
        expires_at=timezone.now() + timedelta(minutes=minutes),
    )
    return item


def tool_response(fake_gemini, call_index: int) -> dict:
    """Respuesta de herramienta que el backend envió al modelo en la llamada `call_index`."""
    last = fake_gemini.calls[call_index]["contents"][-1]
    return last.parts[0].function_response.response
