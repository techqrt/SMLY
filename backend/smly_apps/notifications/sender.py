"""Firebase Cloud Messaging, HTTP v1."""
import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
SENT, GONE, FAILED = "sent", "gone", "failed"


class FcmSender:
    def __init__(self) -> None:
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account

        credentials = service_account.Credentials.from_service_account_file(
            settings.FIREBASE_CREDENTIALS, scopes=[SCOPE]
        )
        self.session = AuthorizedSession(credentials)
        self.url = f"https://fcm.googleapis.com/v1/projects/{credentials.project_id}/messages:send"

    def send(self, token: str, title: str, body: str, data: dict) -> str:
        message = {"token": token, "notification": {"title": title, "body": body}, "data": data}
        response = self.session.post(self.url, json={"message": message}, timeout=10)
        if response.status_code == 200:
            return SENT
        if response.status_code == 404:
            # UNREGISTERED: the app was removed or the token replaced.
            return GONE
        logger.warning("Push refused with status %s", response.status_code)
        return FAILED


def push_sender():
    return import_string(settings.PUSH_SENDER)() if settings.PUSH_SENDER else None
