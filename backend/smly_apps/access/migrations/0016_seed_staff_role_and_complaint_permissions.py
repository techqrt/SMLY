from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("complaint.view", "View every complaint", "complaints", "society"),
    ("complaint.manage", "Assign, review and close complaints", "complaints", "society"),
]
GRANTS = {"society_admin": ["complaint.view", "complaint.manage"]}


def seed(apps, schema_editor):
    apps.get_model("access", "Role").objects.update_or_create(
        code="staff", defaults={"name": "Staff", "level": "society", "is_system": True}
    )
    permission_model = apps.get_model("access", "Permission")
    for code, name, module, level in PERMISSIONS:
        permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": module, "level": level}
        )
    for role_code, codes in GRANTS.items():
        role = apps.get_model("access", "Role").objects.get(code=role_code)
        for permission in permission_model.objects.filter(code__in=codes):
            apps.get_model("access", "RolePermission").objects.get_or_create(role=role, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0015_seed_provider_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
