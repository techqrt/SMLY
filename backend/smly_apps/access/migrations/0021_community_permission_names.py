from django.db import migrations

NAMES = {
    "community.view": "View announcements, notices, events and polls",
    "community.manage": "Publish announcements, notices, events and polls",
}


def rename(apps, schema_editor):
    permission_model = apps.get_model("access", "Permission")
    for code, name in NAMES.items():
        permission_model.objects.filter(code=code).update(name=name)


class Migration(migrations.Migration):
    dependencies = [("access", "0020_seed_community_permissions")]

    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]
