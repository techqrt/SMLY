from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("payment.view", "View online payments and refunds", "payments", "society", True),
    ("payment.refund", "Refund online payments", "payments", "society", True),
    ("payment.reconcile", "Match payments against Razorpay", "payments", "society", True),
    # RWP only: whoever sets the keys decides where residents' money goes.
    ("payment.configure", "Enter a society's Razorpay keys", "payments", "organization", False),
]


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    admin = apps.get_model("access", "Role").objects.get(code="society_admin")
    for code, name, module, level, for_admin in PERMISSIONS:
        permission, _ = permission_model.objects.update_or_create(
            code=code, defaults={"name": name, "module": module, "level": level}
        )
        if for_admin:
            apps.get_model("access", "RolePermission").objects.get_or_create(role=admin, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0010_seed_maintenance_permissions")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
