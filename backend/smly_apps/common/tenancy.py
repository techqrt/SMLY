from dataclasses import dataclass, replace

from django.db import models
from django.http import Http404

from smly.constants import Roles
from smly_apps.common.models import TimeStampedModel


@dataclass(frozen=True)
class Grant:
    role: str
    organization_id: int
    society_ids: frozenset
    permissions: frozenset = frozenset()

    def allows(self, permission: str) -> bool:
        # The super admin holds everything, so no edit to roles can lock RWP out.
        return self.role == Roles.rwp_super_admin or permission in self.permissions


@dataclass(frozen=True)
class TenantScope:
    user_id: int
    grants: tuple = ()
    selected_society_id: int | None = None

    @property
    def society_ids(self) -> frozenset:
        return frozenset().union(*(grant.society_ids for grant in self.grants))

    @property
    def organization_ids(self) -> frozenset:
        return frozenset(grant.organization_id for grant in self.grants)

    def restrict_to_roles(self, roles: tuple) -> "TenantScope":
        """Keeps only what the given roles reach, so a role in one society never carries to another."""
        return replace(self, grants=tuple(grant for grant in self.grants if grant.role in roles))

    def restrict_to_permissions(self, permissions: tuple) -> "TenantScope":
        """Keeps the grants holding any of the permissions."""
        grants = tuple(grant for grant in self.grants if any(grant.allows(code) for code in permissions))
        return replace(self, grants=grants)

    def organization_ids_allowing(self, permission: str) -> frozenset:
        return frozenset(grant.organization_id for grant in self.grants if grant.allows(permission))

    def restrict_to_society(self, society_id: int) -> "TenantScope":
        grants = tuple(
            replace(grant, society_ids=frozenset({society_id}))
            for grant in self.grants
            if society_id in grant.society_ids
        )
        return replace(self, grants=grants, selected_society_id=society_id)


def build_scope(user, society_header: str | None = None) -> TenantScope:
    """Scope comes from active memberships. The header may only select one of the user's societies."""
    from smly_apps.access.models import Membership

    grants = tuple(
        Grant(role, organization_id, society_ids, permissions)
        for role, organization_id, society_ids, permissions in Membership.get_grants(user)
    )
    scope = TenantScope(user_id=user.pk, grants=grants)
    if society_header is None:
        return scope
    if not (society_header.isascii() and society_header.isdigit()) or int(society_header) not in scope.society_ids:
        raise Http404
    return scope.restrict_to_society(int(society_header))


class SocietyScopedQuerySet(models.QuerySet):
    def for_scope(self, scope: TenantScope) -> "SocietyScopedQuerySet":
        return self.filter(society_id__in=scope.society_ids)


class SocietyScopedModel(TimeStampedModel):
    """Base for every society owned table."""

    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="+", editable=False
    )
    society = models.ForeignKey("organizations.Society", on_delete=models.PROTECT, related_name="+")

    objects = SocietyScopedQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs) -> None:
        self.organization_id = self.society.organization_id
        super().save(*args, **kwargs)
