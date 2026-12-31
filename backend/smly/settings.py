from datetime import timedelta
from pathlib import Path

from celery.schedules import crontab
from kombu import Queue

from smly.config import Configurations

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = Configurations.secret_key
DEBUG = Configurations.debug
ALLOWED_HOSTS = Configurations.allowed_hosts
ADMIN_ENABLED = Configurations.admin_enabled

SECURE_SSL_REDIRECT = Configurations.secure_https
SECURE_HSTS_SECONDS = 3600 if Configurations.secure_https else 0
SESSION_COOKIE_SECURE = Configurations.secure_https
CSRF_COOKIE_SECURE = Configurations.secure_https

INSTALLED_APPS = [
    # First, so that `runserver` serves WebSockets too.
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "smly_apps.common",
    "smly_apps.accounts",
    "smly_apps.organizations",
    "smly_apps.access",
    "smly_apps.audit",
    "smly_apps.units",
    "smly_apps.residents",
    "smly_apps.staff",
    "smly_apps.finance",
    "smly_apps.maintenance",
    "smly_apps.payments",
    "smly_apps.security",
    "smly_apps.notifications",
    "smly_apps.visitors",
    "smly_apps.service_providers",
    "smly_apps.complaints",
    "smly_apps.work_orders",
    "smly_apps.community",
    "smly_apps.documents",
    "smly_apps.amenities",
    "smly_apps.parking",
    "smly_apps.assets",
    "smly_apps.directory",
    "smly_apps.attendance",
    "smly_apps.meetings",
    "smly_apps.chat",
    "smly_apps.reports",
    "smly_apps.system",
    "smly_apps.gate_operations",
    "smly_apps.archive",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "smly_apps.common.middleware.RequestContextMiddleware",
]

ROOT_URLCONF = "smly.urls"
WSGI_APPLICATION = "smly.wsgi.application"
ASGI_APPLICATION = "smly.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": Configurations.db_name,
        "USER": Configurations.db_user,
        "PASSWORD": Configurations.db_password,
        "HOST": Configurations.db_host,
        "PORT": Configurations.db_port,
        "OPTIONS": {"connect_timeout": 3},
    }
}
# Old gate records live apart from daily work (ADR 040). Same server unless told otherwise.
DATABASES["archive"] = {
    **DATABASES["default"],
    "NAME": Configurations.archive_db_name,
    "HOST": Configurations.archive_db_host or Configurations.db_host,
}
DATABASE_ROUTERS = ["smly_apps.archive.router.ArchiveRouter"]
ARCHIVE_AFTER_DAYS = Configurations.archive_after_days

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "static"
PRIVATE_MEDIA_ROOT = BASE_DIR / Configurations.private_media_root
STORAGES = {
    "default": {"BACKEND": "smly_apps.common.storage.PrivateStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

BACKUP_DIR = Configurations.backup_dir
BACKUP_KEYS = Configurations.backup_keys
BACKUP_KEEP = max(Configurations.backup_keep, 1)
PG_BIN_DIR = Configurations.pg_bin_dir

CORS_ALLOWED_ORIGINS = Configurations.cors_allowed_origins

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("smly_apps.accounts.authentication.SessionJWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("smly_apps.common.permissions.DenyAll",),
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "smly_apps.common.exceptions.api_exception_handler",
    # 0 means the client address is REMOTE_ADDR and X-Forwarded-For is ignored.
    "NUM_PROXIES": Configurations.num_proxies,
    "DEFAULT_THROTTLE_RATES": {
        "auth_ip": Configurations.throttle_auth_ip,
        "auth_identifier": Configurations.throttle_auth_identifier,
        "auth_login": Configurations.throttle_auth_login,
        "auth_login_total": Configurations.throttle_auth_login_total,
        "auth_password_change": Configurations.throttle_password_change,
        "payment": Configurations.throttle_payment,
        "webhook": Configurations.throttle_webhook,
        "visit_code": Configurations.throttle_visit_code,
        "report_export": Configurations.throttle_report_export,
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SMLY.IO API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["smly_apps.common.permissions.SchemaAccess"],
    # Two apps have a field called `kind`.
    "ENUM_NAME_OVERRIDES": {
        "AdjustmentKindEnum": "smly_apps.maintenance.models.BillAdjustment.Kind",
        "IncidentKindEnum": ["suspicious", "accident", "security", "other"],
        "DeliveryKindEnum": ["food", "courier", "parcel"],
        "ArchiveKindEnum": ["visit", "delivery", "vehicle"],
        "DeliveryChannelEnum": ["push", "email", "sms", "whatsapp"],
        "SenderChannelEnum": ["email", "sms", "whatsapp"],
        "PlatformChannelEnum": ["email", "sms"],
        "WorkerKindEnum": ["maid", "cook", "driver", "nanny", "gardener", "cleaner", "other"],
        "EmergencyContactKindEnum": ["ambulance", "police", "fire", "hospital", "electrician", "plumber", "lift", "other"],
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=Configurations.access_token_minutes),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=Configurations.refresh_token_days),
    "AUTH_HEADER_TYPES": ("Bearer",),
}

DEFAULT_COUNTRY_CODE = Configurations.default_country_code
OTP_SENDER = Configurations.otp_sender
# No SMS or WhatsApp provider is chosen yet; empty means those channels record "skipped".
SMS_SENDER = Configurations.sms_sender
WHATSAPP_SENDER = Configurations.whatsapp_sender
OTP_LENGTH = Configurations.otp_length
OTP_EXPIRY_SECONDS = Configurations.otp_expiry_seconds
OTP_MAX_ATTEMPTS = Configurations.otp_max_attempts
OTP_RESEND_SECONDS = Configurations.otp_resend_seconds
OTP_MAX_SENDS_PER_HOUR = Configurations.otp_max_sends_per_hour
OTP_MAX_REGISTRATIONS_PER_HOUR = Configurations.otp_max_registrations_per_hour
COMPLAINT_MAX_PER_DAY = Configurations.complaint_max_per_day
BROADCAST_MAX_PER_DAY = Configurations.broadcast_max_per_day
# The reply must not wait for the SMS, or its timing shows which numbers have an account.
OTP_SEND_IN_BACKGROUND = Configurations.otp_send_in_background

REDIS_URL = Configurations.redis_url
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    if Configurations.cache_url == "locmem"
    else {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": Configurations.cache_url or REDIS_URL}
}
# A socket waits on Redis in 5 second blocks. The client must wait longer than that, or it gives up
# first and the socket closes; redis-py's own default is also 5 seconds.
REDIS_CHANNEL_HOST = {"address": REDIS_URL, "socket_timeout": 15}
# In memory only reaches sockets held by the same process: local development and tests.
CHANNEL_LAYERS = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
    if Configurations.cache_url == "locmem"
    else {"BACKEND": "channels_redis.core.RedisChannelLayer", "CONFIG": {"hosts": [REDIS_CHANNEL_HOST]}}
}

# Path to the Firebase service account key. Without it no push is sent.
FIREBASE_CREDENTIALS = Configurations.firebase_credentials
PUSH_SENDER = "smly_apps.notifications.sender.FcmSender" if FIREBASE_CREDENTIALS else ""

CELERY_BROKER_URL = REDIS_URL
# Requests queue push messages, so an unreachable broker must fail fast, not stall them.
CELERY_BROKER_CONNECTION_TIMEOUT = 1
CELERY_BROKER_TRANSPORT_OPTIONS = {"socket_connect_timeout": 1, "socket_timeout": 5, "max_retries": 0}
CELERY_TASK_ALWAYS_EAGER = Configurations.celery_eager
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TIMEZONE = TIME_ZONE
# A worker started without -Q takes all of them.
CELERY_TASK_DEFAULT_QUEUE = "celery"
CELERY_TASK_QUEUES = tuple(Queue(name, routing_key=name) for name in ("celery", "urgent", "chat"))
CELERY_BEAT_SCHEDULE = {
    "archive-gate-records": {
        "task": "smly_apps.archive.tasks.archive_old_records",
        "schedule": crontab(hour=20, minute=30),  # UTC: 02:00 the next night in India
    },
    "close-forgotten-entries": {
        "task": "smly_apps.visitors.tasks.close_forgotten_entries", "schedule": crontab(minute=15),
    },
    "cancel-unanswered-bookings": {
        "task": "smly_apps.service_providers.tasks.cancel_unanswered_bookings", "schedule": crontab(minute=45),
    },
    "daily-backup": {  # UTC: 02:30 the next night in India, after the archive job
        "task": "smly_apps.system.tasks.daily_backup", "schedule": crontab(hour=21, minute=0),
    },
    "daily-billing": {"task": "smly_apps.maintenance.tasks.run_daily_billing", "schedule": crontab(hour=1, minute=0)},
    "meeting-reminders": {"task": "smly_apps.meetings.tasks.remind_meetings", "schedule": crontab(minute="*/15")},
    "work-reminders": {"task": "smly_apps.work_orders.tasks.remind_work", "schedule": crontab(hour=5, minute=0)},
    "deliver-notifications": {"task": "smly_apps.notifications.tasks.sweep", "schedule": crontab(minute="*/5")},
    "due-reminders": {  # UTC: 10:00 in India
        "task": "smly_apps.maintenance.tasks.send_due_reminders", "schedule": crontab(hour=4, minute=30),
    },
    "asset-reminders": {  # UTC: 09:00 in India
        "task": "smly_apps.assets.tasks.remind_due_maintenance", "schedule": crontab(hour=3, minute=30),
    },
    "recheck-payments": {"task": "smly_apps.payments.tasks.recheck_open_payments", "schedule": crontab(minute="*/15")},
    "reconcile-settlements": {"task": "smly_apps.payments.tasks.reconcile_daily", "schedule": crontab(hour=2, minute=0)},
}

PAYMENT_GATEWAY = "smly_apps.payments.gateway.RazorpayGateway"
PAYMENT_ENCRYPTION_KEYS = Configurations.payment_encryption_keys

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "smly_apps.common.middleware.RequestIdFilter"}},
    "formatters": {"standard": {"format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "filters": ["request_id"], "formatter": "standard"}
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
