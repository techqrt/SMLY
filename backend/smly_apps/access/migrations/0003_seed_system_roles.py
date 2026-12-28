from django.db import migrations

# (code, name, level). Frozen here so later changes to constants cannot alter history.
ROLES = [
    ("rwp_super_admin", "RWP Super Admin", "organization"),
    ("society_admin", "Society Admin", "society"),
    ("owner", "Flat Owner", "society"),
    ("tenant", "Tenant", "society"),
    ("family_member", "Family Member", "society"),
    ("guard", "Security Guard", "society"),
    ("service_provider", "Service Provider", "society"),
]


def seed(apps, schema_editor):
    role = apps.get_model("access", "Role")
    for code, name, level in ROLES:
        role.objects.update_or_create(code=code, defaults={"name": name, "level": level, "is_system": True})


class Migration(migrations.Migration):
    dependencies = [("access", "0002_initial")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
