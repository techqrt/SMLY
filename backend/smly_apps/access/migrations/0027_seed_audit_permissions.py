from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [("audit.view", "Read audit and sign-in logs")]
GRANTS = {"society_admin": ["audit.view"]}


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    for code, name in PERMISSIONS:
        permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": "system", "level": "society"}
        )
    for role_code, codes in GRANTS.items():
        role = apps.get_model("access", "Role").objects.get(code=role_code)
        for permission in permission_model.objects.filter(code__in=codes):
            apps.get_model("access", "RolePermission").objects.get_or_create(role=role, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0026_seed_report_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
