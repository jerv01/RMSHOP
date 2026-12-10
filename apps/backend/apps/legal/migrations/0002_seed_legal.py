from django.db import migrations

INITIAL_DOCUMENTS = [
    (
        "datos-personales",
        "Política de Tratamiento de Datos Personales",
        (
            "RM Shop recolecta y trata tus datos personales (nombre, correo electrónico, teléfono "
            "y dirección de entrega en Cali, Palmira, Jamundí y Yumbo) únicamente para gestionar "
            "tu cuenta, procesar tus pedidos, coordinar envíos y enviarte notificaciones "
            "transaccionales.\n\n"
            "El pago en línea se procesa a través de nuestra pasarela de pagos autorizada. RM Shop "
            "no almacena números de tarjetas ni credenciales bancarias en sus servidores.\n\n"
            "De conformidad con la Ley 1581 de 2012 (Colombia), como titular de los datos tienes "
            "derecho a conocer, actualizar, rectificar y solicitar la supresión de tu información "
            "personal en cualquier momento."
        ),
    ),
    (
        "terminos",
        "Términos y Condiciones",
        (
            "El uso de la tienda virtual RM Shop implica la aceptación de las condiciones de "
            "compra y despacho vigentes para el Valle del Cauca (Cali, Palmira, Jamundí y Yumbo). "
            "Todos los precios se expresan en pesos colombianos (COP).\n\n"
            "Las tarifas fijas de envío son de $ 5.000 COP para Cali y $ 10.000 COP para Palmira, "
            "Jamundí y Yumbo. No realizamos despachos fuera de estos cuatro municipios.\n\n"
            "Al agregar una prenda al carrito, las unidades quedan reservadas temporalmente "
            "durante 15 minutos. Los pagos en línea se realizan con tarjeta débito o PSE; no "
            "aceptamos tarjetas de crédito. Puedes cancelar un pedido en la plataforma únicamente "
            "mientras esté pendiente de pago.\n\n"
            "La gestión de cambios, garantías, devoluciones y reembolsos posteriores a la compra "
            "se atiende directamente con la marca a través de nuestro canal de WhatsApp."
        ),
    ),
    (
        "garantias",
        "Política de Garantías",
        (
            "RM Shop respalda la calidad de sus prendas de autor ante defectos de fabricación, "
            "costuras o materiales. Para solicitar una revisión de garantía o un cambio de talla, "
            "la prenda debe conservar sus etiquetas originales, no presentar señales de uso "
            "indebido ni lavado incorrecto y contar con el número de pedido.\n\n"
            "Todos los cambios, garantías, devoluciones y reembolsos se gestionan directamente con "
            "nuestro equipo fuera del sitio web mediante WhatsApp, donde te indicaremos el paso a "
            "paso de recepción y respuesta."
        ),
    ),
]

INITIAL_CONTACT = {
    "whatsapp_number": "573000000000",
    "whatsapp_message": "Hola RM Shop, necesito ayuda con un cambio, garantía o devolución.",
}


def seed_legal(apps, schema_editor):
    LegalDocument = apps.get_model("legal", "LegalDocument")
    PostSaleContact = apps.get_model("legal", "PostSaleContact")

    for slug, title, content in INITIAL_DOCUMENTS:
        LegalDocument.objects.get_or_create(
            slug=slug,
            defaults={"title": title, "content": content},
        )

    PostSaleContact.objects.get_or_create(pk=1, defaults=INITIAL_CONTACT)


def unseed_legal(apps, schema_editor):
    LegalDocument = apps.get_model("legal", "LegalDocument")
    PostSaleContact = apps.get_model("legal", "PostSaleContact")

    LegalDocument.objects.filter(slug__in=[slug for slug, _, _ in INITIAL_DOCUMENTS]).delete()
    PostSaleContact.objects.filter(pk=1).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("legal", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_legal, unseed_legal),
    ]
