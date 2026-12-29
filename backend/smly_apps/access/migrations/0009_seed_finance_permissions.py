from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("finance.view", "View funds and the ledger", "finance", "society"),
    ("finance.manage", "Create funds and record opening balances", "finance", "society"),
    ("finance.transfer", "Move money between funds and reverse entries", "finance", "society"),
]


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    admin = apps.get_model("access", "Role").objects.get(code="society_admin")
    for code, name, module, level in PERMISSIONS:
        permission, _ = permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": module, "level": level}
        )
        apps.get_model("access", "RolePermission").objects.get_or_create(role=admin, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0008_seed_staff_user_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
