from django.urls import path

from smly_apps.access.controllers.role import PermissionController, RoleController

urlpatterns = [
    path("permissions/", PermissionController.get_all),
    path("roles/", RoleController.collection),
    path("roles/<int:role_id>/", RoleController.detail),
    path("roles/<int:role_id>/permissions/", RoleController.set_permissions),
]
