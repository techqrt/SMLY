from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("work.view", "View work orders", "work_orders", "society"),
    ("work.manage", "Create, assign and close work orders", "work_orders", "society"),
    ("work.approve", "Approve work orders above the budget limit", "work_orders", "society"),
]
GRANTS = {"society_admin": ["work.view", "work.manage", "work.approve"]}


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
    dependencies = [("access", "0016_seed_staff_role_and_complaint_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
