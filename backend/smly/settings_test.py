import base64

from smly.settings import *  # noqa: F401,F403
from smly.settings import INSTALLED_APPS

INSTALLED_APPS = INSTALLED_APPS + ["smly_apps.testsupport"]
OTP_SENDER = "smly_apps.testsupport.sender.MemoryOtpSender"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
PAYMENT_GATEWAY = "smly_apps.testsupport.gateway.FakeGateway"
# A throwaway key for tests only.
PAYMENT_ENCRYPTION_KEYS = [base64.urlsafe_b64encode(b"test-only-payment-key-32-bytes!!").decode()]
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
PUSH_SENDER = "smly_apps.testsupport.push.MemoryPushSender"
CELERY_TASK_ALWAYS_EAGER = True
OTP_SEND_IN_BACKGROUND = False
