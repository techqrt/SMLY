from django.urls import path

from smly_apps.accounts.controllers.auth import AuthController
from smly_apps.accounts.controllers.profile import ProfileController
from smly_apps.accounts.controllers.session import SessionController

urlpatterns = [
    path("register/", AuthController.register),
    path("send-otp/", AuthController.send_otp),
    path("verify-otp/", AuthController.verify_otp),
    path("login/", AuthController.login),
    path("refresh-token/", AuthController.refresh_token),
    path("logout/", AuthController.logout),
    path("forgot-password/", AuthController.forgot_password),
    path("reset-password/", AuthController.reset_password),
    path("change-password/", AuthController.change_password),
    path("profile/", ProfileController.get),
    path("profile/update/", ProfileController.update),
    path("roles/", ProfileController.roles),
    path("permissions/", ProfileController.permissions),
    path("sessions/", SessionController.get_all),
    path("sessions/<uuid:session_id>/", SessionController.revoke),
]
