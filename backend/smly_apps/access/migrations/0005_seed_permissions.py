from django.db import migrations

# Frozen here so later changes to the registry cannot alter history.
PERMISSIONS = [
    ("organization.view", "View the organization", "organization", "organization"),
    ("organization.manage", "Manage the organization and its settings", "organization", "organization"),
    ("society.create", "Create societies", "society", "organization"),
    ("society.manage", "Manage every society", "society", "organization"),
    ("society.deactivate", "Deactivate societies", "society", "organization"),
    ("society.update_contact", "Edit society address and contacts", "society", "society"),
    ("society_settings.manage", "View and change society settings", "society", "society"),
    ("admin.manage", "Appoint and remove society admins", "access", "organization"),
    ("role.view", "View roles and permissions", "access", "organization"),
    ("role.manage", "Create roles and set their permissions", "access", "organization"),
]
SOCIETY_ADMIN = ["society.update_contact", "society_settings.manage"]


def seed(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    for code, name, module, level in PERMISSIONS:
        permission_model.objects.update_or_create(code=code, defaults={"name": name, "module": module, "level": level})
    admin = apps.get_model("access", "Role").objects.get(code="society_admin")
    for permission in permission_model.objects.filter(code__in=SOCIETY_ADMIN):
        apps.get_model("access", "RolePermission").objects.get_or_create(role=admin, permission=permission)


class Migration(migrations.Migration):
    dependencies = [("access", "0004_schema")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
