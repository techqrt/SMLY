from django.db import migrations


def seed(apps, schema_editor):
    """Frozen here so later changes to the registry cannot alter history."""
    permission, _ = apps.get_model("access", "Permission").objects.update_or_create(
        code="notification.manage",
        defaults={"name": "Set up the society's senders", "module": "notifications", "level": "society"},
    )
    role = apps.get_model("access", "Role").objects.get(code="society_admin")
    apps.get_model("access", "RolePermission").objects.get_or_create(role=role, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0017_seed_work_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
