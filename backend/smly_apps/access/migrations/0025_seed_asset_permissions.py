from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("asset.view", "View assets and inventory"),
    ("asset.manage", "Manage assets and inventory"),
    ("asset.record", "Record upkeep done and stock issued"),
]
GRANTS = {"society_admin": ["asset.view", "asset.manage"], "staff": ["asset.record"]}


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    for code, name in PERMISSIONS:
        permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": "assets", "level": "society"}
        )
    for role_code, codes in GRANTS.items():
        role = apps.get_model("access", "Role").objects.get(code=role_code)
        for permission in permission_model.objects.filter(code__in=codes):
            apps.get_model("access", "RolePermission").objects.get_or_create(role=role, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0024_seed_parking_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
