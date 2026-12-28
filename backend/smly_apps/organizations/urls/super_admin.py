from django.urls import path

from smly_apps.organizations.controllers.admin import AdminController
from smly_apps.organizations.controllers.organization import OrganizationController
from smly_apps.organizations.controllers.society import SuperAdminSocietyController

urlpatterns = [
    path("organizations/", OrganizationController.get_all),
    path("organizations/<int:organization_id>/", OrganizationController.detail),
    path("settings/", OrganizationController.settings),
    path("societies/", SuperAdminSocietyController.collection),
    path("societies/<int:society_id>/", SuperAdminSocietyController.detail),
    path("admins/", AdminController.collection),
    path("admins/<int:admin_id>/", AdminController.detail),
]
