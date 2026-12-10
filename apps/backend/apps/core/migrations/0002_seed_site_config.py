from django.db import migrations

DEFAULT_INSTAGRAM_URL = "https://www.instagram.com/rmshop/"


def seed_site_config(apps, schema_editor):
    SiteConfig = apps.get_model("core", "SiteConfig")
    SiteConfig.objects.get_or_create(
        pk=1,
        defaults={"instagram_url": DEFAULT_INSTAGRAM_URL},
    )


def unseed_site_config(apps, schema_editor):
    SiteConfig = apps.get_model("core", "SiteConfig")
    SiteConfig.objects.filter(pk=1).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_site_config, unseed_site_config),
    ]
