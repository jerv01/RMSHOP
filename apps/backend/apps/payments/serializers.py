from collections.abc import Mapping

from rest_framework import serializers

from apps.core.exceptions import ApiError
from apps.orders.serializers import OrderSerializer
from apps.payments.models import Payment, PaymentMethod
from apps.payments.services import DEBIT_PAYMENT_METHOD_IDS, ONLY_DEBIT_MESSAGE

_PSE_REQUIRED_FIELDS = [
    "financial_institution",
    "entity_type",
    "identification_type",
    "identification_number",
    "phone_area_code",
    "phone_number",
    "zip_code",
    "street_number",
    "neighborhood",
]

_REQUIRED_FIELD_MESSAGES = {
    "token": "No se recibió el token de la tarjeta. Intenta de nuevo.",
    "payment_method_id": "Selecciona la franquicia de tu tarjeta débito.",
    "financial_institution": "Selecciona tu banco.",
    "entity_type": "Selecciona el tipo de persona.",
    "identification_type": "Selecciona el tipo de documento.",
    "identification_number": "Ingresa tu número de documento.",
    "phone_area_code": "Ingresa el indicativo telefónico.",
    "phone_number": "Ingresa tu número de teléfono.",
    "zip_code": "Ingresa el código postal.",
    "street_number": "Ingresa la nomenclatura o número de dirección.",
    "neighborhood": "Ingresa tu barrio.",
}


class StartPaymentInputSerializer(serializers.Serializer):
    """Datos para iniciar el pago. Para tarjeta débito solo llega el token del Card Payment Brick,
    nunca el número de la tarjeta (HU-19)."""

    method = serializers.ChoiceField(
        choices=PaymentMethod.choices,
        error_messages={
            "required": "Selecciona un medio de pago.",
            "invalid_choice": "Selecciona un medio de pago válido (tarjeta débito o PSE).",
        },
    )

    # Tarjeta débito (Card Payment Brick)
    token = serializers.CharField(
        max_length=64,
        required=False,
        error_messages={"max_length": "El token de la tarjeta no es válido."},
    )
    payment_method_id = serializers.CharField(max_length=30, required=False)
    payment_type = serializers.CharField(max_length=30, required=False, default="debit_card")

    # Datos del pagador (opcionales en tarjeta, obligatorios en PSE)
    first_name = serializers.CharField(
        max_length=60,
        required=False,
        error_messages={"max_length": "El nombre no puede superar 60 caracteres."},
    )
    last_name = serializers.CharField(
        max_length=60,
        required=False,
        error_messages={"max_length": "El apellido no puede superar 60 caracteres."},
    )
    identification_type = serializers.CharField(
        max_length=10,
        required=False,
        error_messages={"max_length": "El tipo de documento no es válido."},
    )
    identification_number = serializers.CharField(
        max_length=20,
        required=False,
        error_messages={"max_length": "El número de documento no puede superar 20 caracteres."},
    )

    # PSE (HU-20)
    financial_institution = serializers.CharField(max_length=20, required=False)
    entity_type = serializers.ChoiceField(
        choices=[("individual", "Persona natural"), ("association", "Persona jurídica")],
        required=False,
        error_messages={
            "invalid_choice": "Selecciona un tipo de persona válido (natural o jurídica).",
        },
    )
    phone_area_code = serializers.RegexField(
        r"^[0-9]{1,4}$",
        required=False,
        error_messages={"invalid": "Ingresa un indicativo válido de 1 a 4 dígitos."},
    )
    phone_number = serializers.RegexField(
        r"^[0-9 -]{7,15}$",
        required=False,
        error_messages={"invalid": "Ingresa un teléfono válido de 7 a 15 dígitos."},
    )
    zip_code = serializers.RegexField(
        r"^[0-9]{4,10}$",
        required=False,
        error_messages={"invalid": "Ingresa un código postal válido de 4 a 10 dígitos."},
    )
    street_number = serializers.CharField(
        max_length=20,
        required=False,
        error_messages={"max_length": "La nomenclatura no puede superar 20 caracteres."},
    )
    neighborhood = serializers.CharField(
        max_length=60,
        required=False,
        error_messages={"max_length": "El barrio no puede superar 60 caracteres."},
    )

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)

        errors: dict[str, list] = {}
        ret = None
        try:
            ret = super().to_internal_value(data)
        except serializers.ValidationError as exc:
            if isinstance(exc.detail, dict):
                errors = {
                    key: list(value) if isinstance(value, list) else [value]
                    for key, value in exc.detail.items()
                }
            else:
                raise

        method = ret["method"] if ret is not None else data.get("method")
        if "method" not in errors and method in (PaymentMethod.DEBIT_CARD, PaymentMethod.PSE):
            required = (
                ["token", "payment_method_id"]
                if method == PaymentMethod.DEBIT_CARD
                else _PSE_REQUIRED_FIELDS
            )
            for name in required:
                if name in errors:
                    continue
                raw_val = data.get(name)
                if raw_val is None or (isinstance(raw_val, str) and not raw_val.strip()):
                    errors[name] = [_REQUIRED_FIELD_MESSAGES[name]]

            if (
                method == PaymentMethod.DEBIT_CARD
                and "payment_method_id" not in errors
                and str(data.get("payment_method_id") or "").strip()
            ):
                pm_id = str(data.get("payment_method_id") or "").strip()
                raw_type = data.get("payment_type")
                p_type = "debit_card" if raw_type in (None, "") else str(raw_type).strip()
                if pm_id not in DEBIT_PAYMENT_METHOD_IDS or p_type != "debit_card":
                    # Conserva only_debit_allowed cuando es el único fallo (AC-HU-19-2);
                    # si hay otros errores, acumula todo en fields (AC-HU-63-2).
                    if not errors:
                        raise ApiError(
                            detail=ONLY_DEBIT_MESSAGE,
                            code="only_debit_allowed",
                            fields={"payment_method_id": [ONLY_DEBIT_MESSAGE]},
                        )
                    errors["payment_method_id"] = [ONLY_DEBIT_MESSAGE]

        if errors:
            raise serializers.ValidationError(errors)
        return ret


class PaymentSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "method",
            "status",
            "status_label",
            "status_detail",
            "amount",
            "redirect_url",
            "created_at",
        ]


class PaymentResultSerializer(serializers.Serializer):
    order = OrderSerializer()
    payment = PaymentSerializer(allow_null=True)


class PseBankSerializer(serializers.Serializer):
    id = serializers.CharField()
    description = serializers.CharField()
