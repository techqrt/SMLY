from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("notification.broadcast", "Send messages to residents"),
    ("notification.emergency", "Send emergency alerts"),
]
GRANTS = {
    "society_admin": ["notification.broadcast", "notification.emergency"],
    "guard": ["notification.emergency"],
}


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    for code, name in PERMISSIONS:
        permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": "notifications", "level": "society"}
        )
    for role_code, codes in GRANTS.items():
        role = apps.get_model("access", "Role").objects.get(code=role_code)
        for permission in permission_model.objects.filter(code__in=codes):
            apps.get_model("access", "RolePermission").objects.get_or_create(role=role, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0018_seed_notification_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
