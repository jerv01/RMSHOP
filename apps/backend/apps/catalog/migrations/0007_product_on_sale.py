from django.db import migrations, models
from django.db.models import F


def backfill_on_sale(apps, schema_editor):
    """Conserva en oferta las prendas que hoy muestran descuento (previous_price > price)."""
    Product = apps.get_model("catalog", "Product")
    Product.objects.filter(
        previous_price__isnull=False,
        previous_price__gt=F("price"),
    ).update(on_sale=True)


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0006_productvariant"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="on_sale",
            field=models.BooleanField(
                default=False,
                help_text="Controla manualmente si la prenda se muestra en oferta (HU-6, HU-7).",
            ),
        ),
        migrations.RunPython(backfill_on_sale, migrations.RunPython.noop),
    ]
