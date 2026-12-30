import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.conf import settings
from django.db import connection, connections, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from smly.constants import Constants
from smly_apps.accounts.exceptions import OtpLimit
from smly_apps.accounts.models import OtpChallenge, User
from smly_apps.accounts.sender import get_sender

logger = logging.getLogger(__name__)
_senders = ThreadPoolExecutor(max_workers=8, thread_name_prefix="otp")


def _send_in_background(identifier: str, message: str) -> None:
    try:
        get_sender().send(identifier, message)
    except Exception as error:
        # The type only: a provider's error text can hold the number or the code.
        logger.error("A sign-in code could not be sent: %s", type(error).__name__)
    finally:
        connections.close_all()


class OtpService:
    @staticmethod
    def issue(
        purpose: str, identifier: str, pending_name: str = "", pending_password: str = ""
    ) -> OtpChallenge:
        """Always creates a challenge, so the answer never shows whether an account exists."""
        user = User.get_by_identifier(identifier)
        code = "".join(secrets.choice("0123456789") for _ in range(settings.OTP_LENGTH))
        with transaction.atomic():
            OtpService._check_send_limits(identifier, purpose)
            OtpChallenge.objects.filter(identifier=identifier, purpose=purpose, used_at__isnull=True).update(
                used_at=timezone.now()
            )
            challenge = OtpChallenge(
                purpose=purpose,
                identifier=identifier,
                user=user,
                pending_name=pending_name,
                pending_password=pending_password,
                expires_at=timezone.now() + timedelta(seconds=settings.OTP_EXPIRY_SECONDS),
            )
            challenge.code_hash = OtpService._hash(challenge.id, code)
            challenge.save()
        OtpService._deliver(challenge, code)
        return challenge

    @staticmethod
    def consume(challenge_id, code: str, purposes: tuple) -> OtpChallenge | None:
        """Returns the challenge when the code is right. A wrong try is committed, not rolled back."""
        with transaction.atomic():
            challenge = OtpChallenge.objects.select_for_update().filter(pk=challenge_id, purpose__in=purposes).first()
            if challenge is None or challenge.used_at or challenge.expires_at <= timezone.now():
                return None
            if challenge.attempts >= settings.OTP_MAX_ATTEMPTS:
                return None
            challenge.attempts += 1
            matched = constant_time_compare(challenge.code_hash, OtpService._hash(challenge.id, code))
            if matched:
                challenge.used_at = timezone.now()
            challenge.save(update_fields=["attempts", "used_at"])
        return challenge if matched else None

    @staticmethod
    def _check_send_limits(identifier: str, purpose: str) -> None:
        with connection.cursor() as cursor:
            # Serializes parallel requests for one identifier until the transaction ends.
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [identifier])
        now = timezone.now()
        recent = OtpChallenge.objects.filter(identifier=identifier)
        if recent.filter(created_at__gt=now - timedelta(seconds=settings.OTP_RESEND_SECONDS)).exists():
            raise OtpLimit(Constants.otp_wait)
        if recent.filter(created_at__gt=now - timedelta(hours=1)).count() >= settings.OTP_MAX_SENDS_PER_HOUR:
            raise OtpLimit(Constants.otp_hourly_limit)
        if purpose == OtpChallenge.Purpose.REGISTER:
            OtpService._check_registration_cap(now)

    @staticmethod
    def _check_registration_cap(now) -> None:
        """A registration texts any number, so all of them together are capped. It covers
        known numbers too, or a full cap would show which numbers have an account."""
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext('otp-registrations'))")
        sent = OtpChallenge.objects.filter(
            purpose=OtpChallenge.Purpose.REGISTER, created_at__gt=now - timedelta(hours=1)
        ).count()
        if sent >= settings.OTP_MAX_REGISTRATIONS_PER_HOUR:
            raise OtpLimit(Constants.otp_busy)

    @staticmethod
    def _deliver(challenge: OtpChallenge, code: str) -> None:
        registering = challenge.purpose == OtpChallenge.Purpose.REGISTER
        if registering and challenge.user:
            message = "You already have an account. Sign in or reset your password."
        elif registering or (challenge.user and challenge.user.is_active):
            message = f"Your SMLY code is {code}"
        else:
            return
        if settings.OTP_SEND_IN_BACKGROUND:
            _senders.submit(_send_in_background, challenge.identifier, message)
        else:
            get_sender().send(challenge.identifier, message)

    @staticmethod
    def _hash(challenge_id, code: str) -> str:
        return salted_hmac("smly.otp", f"{challenge_id}:{code}", algorithm="sha256").hexdigest()
