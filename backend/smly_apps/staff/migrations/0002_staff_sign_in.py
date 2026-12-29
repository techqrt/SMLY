from django.contrib.auth.hashers import make_password
from django.db import migrations


def give_sign_in(apps, schema_editor):
    """Staff already on record get the account and role that new staff are given."""
    Staff = apps.get_model("staff", "Staff")
    User = apps.get_model("accounts", "User")
    Membership = apps.get_model("access", "Membership")
    role = apps.get_model("access", "Role").objects.get(code="staff")
    waiting = Staff.objects.filter(left_on__isnull=True, user__isnull=True).exclude(phone="")
    for staff in waiting.exclude(staff_type="guard").iterator():
        user = User.objects.filter(phone=staff.phone).first()
        if user is None:
            user = User.objects.create(phone=staff.phone, name=staff.name, password=make_password(None))
        if not user.is_active:
            continue
        if Staff.objects.filter(society_id=staff.society_id, user=user, left_on__isnull=True).exists():
            continue
        staff.user = user
        staff.save(update_fields=["user"])
        Membership.objects.update_or_create(
            user=user, society_id=staff.society_id, role=role,
            defaults={"organization_id": staff.organization_id, "is_active": True},
        )


class Migration(migrations.Migration):
    dependencies = [("staff", "0001_initial"), ("access", "0016_seed_staff_role_and_complaint_permissions")]

    operations = [migrations.RunPython(give_sign_in, migrations.RunPython.noop)]
