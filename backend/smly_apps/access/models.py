from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from smly_apps.common.models import ActiveModel
from smly_apps.organizations.models import Society


class Role(ActiveModel):
    class Level(models.TextChoices):
        ORGANIZATION = "organization"
        SOCIETY = "society"

    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    level = models.CharField(max_length=20, choices=Level.choices)
    is_system = models.BooleanField(default=False)
    description = models.CharField(max_length=300, blank=True, default="")
    # Empty for built-in roles.
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    permissions = models.ManyToManyField("Permission", through="RolePermission", related_name="+")

    class Meta:
        db_table = "roles"

    def __str__(self) -> str:
        return self.code


class Permission(models.Model):
    code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=150)
    module = models.CharField(max_length=50)
    level = models.CharField(max_length=20, choices=Role.Level.choices)

    class Meta:
        db_table = "permissions"
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="+")
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE, related_name="+")

    class Meta:
        db_table = "role_permissions"
        constraints = [models.UniqueConstraint(fields=["role", "permission"], name="role_permissions_unique")]


class Membership(ActiveModel):
    """What one user may do, and where."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="+")
    society = models.ForeignKey(Society, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="+")
    entered_name = models.CharField(max_length=150, blank=True, default="")
    """What an admin was called when this society added them."""

    class Meta:
        db_table = "memberships"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "organization", "role"],
                condition=Q(society__isnull=True, is_active=True),
                name="memberships_unique_organization_role",
            ),
            models.UniqueConstraint(
                fields=["user", "society", "role"],
                condition=Q(society__isnull=False, is_active=True),
                name="memberships_unique_society_role",
            ),
        ]

    def save(self, *args, **kwargs) -> None:
        self._check_placement()
        super().save(*args, **kwargs)

    def _check_placement(self) -> None:
        is_organization_role = self.role.level == Role.Level.ORGANIZATION
        if is_organization_role != (self.society_id is None):
            raise ValidationError("Organization roles take no society; society roles require one")
        if self.society_id and self.society.organization_id != self.organization_id:
            raise ValidationError("The society does not belong to the organization")
        if self.role.organization_id and self.role.organization_id != self.organization_id:
            raise ValidationError("The role does not belong to the organization")

    @staticmethod
    def in_force(user) -> models.QuerySet:
        """Memberships whose role, organization and society are all still active."""
        return (
            Membership.objects.filter(user=user, is_active=True, role__is_active=True, organization__is_active=True)
            .filter(Q(society__isnull=True) | Q(society__is_active=True))
            .order_by("pk")
        )

    @staticmethod
    def get_grants(user) -> list[tuple]:
        """Returns (role code, organization id, society ids, permission codes) per membership in force."""
        if not user.is_active:
            return []
        rows = list(
            Membership.in_force(user).values_list("role__code", "organization_id", "society_id", "role_id")
        )
        permissions: dict = {}
        for role_id, code in RolePermission.objects.filter(role_id__in=[row[3] for row in rows]).values_list(
            "role_id", "permission__code"
        ):
            permissions.setdefault(role_id, set()).add(code)
        organization_ids = [organization_id for _, organization_id, society_id, _ in rows if society_id is None]
        societies: dict = {}
        if organization_ids:
            for society_id, organization_id in Society.objects.filter(
                organization_id__in=organization_ids, is_active=True
            ).values_list("id", "organization_id"):
                societies.setdefault(organization_id, set()).add(society_id)
        return [
            (
                role,
                organization_id,
                frozenset({society_id} if society_id else societies.get(organization_id, ())),
                frozenset(permissions.get(role_id, ())),
            )
            for role, organization_id, society_id, role_id in rows
        ]
