from django.urls import path

from smly_apps.organizations.controllers.society import SocietyController

urlpatterns = [
    path("", SocietyController.collection),
    path("<int:society_id>/", SocietyController.detail),
    path("<int:society_id>/settings/", SocietyController.settings),
]
