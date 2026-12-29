from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("staff.view", "View the society's staff", "staff", "society"),
    ("staff.manage", "Add, edit and remove staff", "staff", "society"),
    ("user.view", "View accounts of the society's people", "users", "society"),
    ("user.edit", "Correct names on accounts", "users", "society"),
    ("user.manage", "Create and deactivate accounts", "users", "organization"),
]


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    admin = apps.get_model("access", "Role").objects.get(code="society_admin")
    for code, name, module, level in PERMISSIONS:
        permission, _ = permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": module, "level": level}
        )
        if level == "society":
            apps.get_model("access", "RolePermission").objects.get_or_create(role=admin, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0007_seed_resident_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
