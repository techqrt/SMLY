from django.conf import settings
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from smly_apps.common.tenancy import build_scope

SOCIETY_HEADER = "X-Society-Id"


class DenyAll(BasePermission):
    """Default permission: an endpoint must state who may call it."""

    def has_permission(self, request: Request, view) -> bool:
        return False


class SchemaAccess(BasePermission):
    def has_permission(self, request: Request, view) -> bool:
        return settings.DEBUG or bool(request.user and request.user.is_staff)


def _scoped_permission(narrow) -> type[BasePermission]:
    class Scoped(BasePermission):
        def has_permission(self, request: Request, view) -> bool:
            if not (request.user and request.user.is_authenticated and request.user.is_active):
                return False
            scope = narrow(build_scope(request.user, request.headers.get(SOCIETY_HEADER)))
            if not scope.grants:
                return False
            request.scope = scope
            return True

    return Scoped


def has_role(*roles: str) -> type[BasePermission]:
    """Allows users holding one of the roles and puts their limited scope on `request.scope`."""
    return _scoped_permission(lambda scope: scope.restrict_to_roles(roles))


def has_permission(*permissions: str) -> type[BasePermission]:
    """Allows users whose roles grant any of the permissions, limited to where they are granted."""
    return _scoped_permission(lambda scope: scope.restrict_to_permissions(permissions))


IsMember = _scoped_permission(lambda scope: scope)
"""Any active membership, whatever the role."""


def by_method(**rules: type[BasePermission]) -> type[BasePermission]:
    """One permission per HTTP method on a shared path, e.g. by_method(GET=..., POST=...)."""

    class ByMethod(BasePermission):
        def has_permission(self, request: Request, view) -> bool:
            rule = rules.get(request.method)
            if rule is None:
                # Let DRF answer 405 for a method the view does not have at all.
                return request.method not in view.allowed_methods
            return rule().has_permission(request, view)

    return ByMethod
