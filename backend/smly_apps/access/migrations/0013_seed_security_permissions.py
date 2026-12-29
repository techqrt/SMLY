from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("security.view", "View gates, shifts, incidents and handovers", "security", "society"),
    ("security.manage", "Plan shifts and gates, and close incidents", "security", "society"),
    ("security.duty", "Check in to duty and write handovers", "security", "society"),
]
GRANTS = {"society_admin": ["security.view", "security.manage"], "guard": ["security.view", "security.duty"]}


def seed(apps, schema_editor):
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
    dependencies = [("access", "0012_seed_expense_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
