from django.db import migrations
from django.utils import timezone


def remove_blank(apps, schema_editor):
    """A registration with no plate let any unreadable plate in without asking."""
    model = apps.get_model("gate_operations", "ResidentVehicle")
    rows = model.objects.using(schema_editor.connection.alias)
    rows.filter(plate="", removed_at__isnull=True).update(removed_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("gate_operations", "0002_delivery_closed_automatically_delivery_collected_by_and_more")]
    operations = [migrations.RunPython(remove_blank, migrations.RunPython.noop)]
