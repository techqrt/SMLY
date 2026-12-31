from decouple import Csv, config


class Configurations:
    secret_key: str = config("SECRET_KEY")
    debug: bool = config("DEBUG", default=False, cast=bool)
    allowed_hosts: list = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
    cors_allowed_origins: list = config("CORS_ALLOWED_ORIGINS", default="", cast=Csv())
    admin_enabled: bool = config("ADMIN_ENABLED", default=False, cast=bool)

    secure_https: bool = config("SECURE_HTTPS", default=True, cast=bool)

    db_name: str = config("DB_NAME", default="smly")
    db_user: str = config("DB_USER", default="postgres")
    db_password: str = config("DB_PASSWORD", default="")
    db_host: str = config("DB_HOST", default="localhost")
    db_port: str = config("DB_PORT", default="5432")

    archive_db_name: str = config("ARCHIVE_DB_NAME", default="smly_archive")
    archive_db_host: str = config("ARCHIVE_DB_HOST", default="")
    archive_after_days: int = config("ARCHIVE_AFTER_DAYS", default=30, cast=int)

    redis_url: str = config("REDIS_URL", default="redis://localhost:6379/0")
    celery_eager: bool = config("CELERY_TASK_ALWAYS_EAGER", default=False, cast=bool)
    private_media_root: str = config("PRIVATE_MEDIA_ROOT", default="private_media")
    # Backups are off until both are set. Newest key first, comma separated.
    backup_dir: str = config("BACKUP_DIR", default="")
    backup_keys: list = config("BACKUP_KEY", default="", cast=Csv())
    backup_keep: int = config("BACKUP_KEEP", default=30, cast=int)
    # Where `pg_dump` and `pg_restore` are, if not on the PATH.
    pg_bin_dir: str = config("PG_BIN_DIR", default="")

    # Empty means "use Redis". `locmem` keeps rate limit counters in the process.
    cache_url: str = config("CACHE_URL", default="")
    num_proxies: int = config("NUM_PROXIES", default=0, cast=int)

    default_country_code: str = config("DEFAULT_COUNTRY_CODE", default="+91")
    otp_sender: str = config("OTP_SENDER", default="smly_apps.accounts.sender.ConsoleOtpSender")
    sms_sender: str = config("SMS_SENDER", default="")
    whatsapp_sender: str = config("WHATSAPP_SENDER", default="")
    otp_length: int = config("OTP_LENGTH", default=6, cast=int)
    otp_expiry_seconds: int = config("OTP_EXPIRY_SECONDS", default=300, cast=int)
    otp_max_attempts: int = config("OTP_MAX_ATTEMPTS", default=5, cast=int)
    otp_resend_seconds: int = config("OTP_RESEND_SECONDS", default=60, cast=int)
    otp_max_sends_per_hour: int = config("OTP_MAX_SENDS_PER_HOUR", default=5, cast=int)

    otp_max_registrations_per_hour: int = config("OTP_MAX_REGISTRATIONS_PER_HOUR", default=200, cast=int)
    # Complaints one resident may raise in a day. Admins are not limited.
    complaint_max_per_day: int = config("COMPLAINT_MAX_PER_DAY", default=20, cast=int)
    # Broadcasts one society may send in a day. Emergencies are not counted.
    broadcast_max_per_day: int = config("BROADCAST_MAX_PER_DAY", default=20, cast=int)
    otp_send_in_background: bool = config("OTP_SEND_IN_BACKGROUND", default=True, cast=bool)

    access_token_minutes: int = config("ACCESS_TOKEN_MINUTES", default=15, cast=int)
    refresh_token_days: int = config("REFRESH_TOKEN_DAYS", default=30, cast=int)
    throttle_auth_ip: str = config("THROTTLE_AUTH_IP", default="30/minute")
    throttle_auth_identifier: str = config("THROTTLE_AUTH_IDENTIFIER", default="10/hour")
    throttle_auth_login: str = config("THROTTLE_AUTH_LOGIN", default="10/hour")
    throttle_auth_login_total: str = config("THROTTLE_AUTH_LOGIN_TOTAL", default="50/hour")
    throttle_password_change: str = config("THROTTLE_PASSWORD_CHANGE", default="10/hour")

    # Newest first, comma separated. Make one with `Fernet.generate_key()`.
    payment_encryption_keys: list = config("PAYMENT_ENCRYPTION_KEY", default="", cast=Csv())
    throttle_payment: str = config("THROTTLE_PAYMENT", default="30/minute")
    throttle_webhook: str = config("THROTTLE_WEBHOOK", default="600/minute")

    throttle_visit_code: str = config("THROTTLE_VISIT_CODE", default="20/minute")
    throttle_report_export: str = config("THROTTLE_REPORT_EXPORT", default="10/minute")

    firebase_credentials: str = config("FIREBASE_CREDENTIALS", default="")

    pagination_count: int = 10
    pagination_max_limit: int = 100
