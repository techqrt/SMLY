from concurrent.futures import ThreadPoolExecutor

from django.db import connection
from django.test import TransactionTestCase

from smly_apps.accounts.exceptions import OtpLimit, Unauthorized
from smly_apps.accounts.models import OtpChallenge, UserSession
from smly_apps.accounts.otp import OtpService
from smly_apps.accounts.sessions import SessionService
from smly_apps.testsupport.factories import make_user
from smly_apps.testsupport.sender import MemoryOtpSender

PHONE = "+919000000001"


def in_parallel(action, times: int) -> list:
    def run(_):
        try:
            return action()
        except (OtpLimit, Unauthorized) as error:
            return type(error).__name__
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=times) as pool:
        return list(pool.map(run, range(times)))


class LockingTests(TransactionTestCase):
    """Real commits, so that row and advisory locks are exercised."""

    serialized_rollback = True

    def setUp(self):
        MemoryOtpSender.outbox.clear()
        self.user = make_user(PHONE)

    def test_parallel_sends_issue_one_code(self):
        results = in_parallel(lambda: OtpService.issue("login", PHONE), 8)
        self.assertEqual(results.count("OtpLimit"), 7)
        self.assertEqual(len(MemoryOtpSender.outbox), 1)

    def test_parallel_guesses_cannot_pass_the_attempt_limit(self):
        challenge = OtpService.issue("login", PHONE)
        in_parallel(lambda: OtpService.consume(challenge.id, "not-it", ("login",)), 12)
        self.assertEqual(OtpChallenge.objects.get().attempts, 5)

    def test_parallel_use_of_one_refresh_token_gives_one_winner(self):
        token = SessionService.start(self.user)["refreshToken"]
        results = in_parallel(lambda: SessionService.rotate(token), 6)
        self.assertEqual(results.count("Unauthorized"), 5)
        self.assertIsNotNone(UserSession.objects.get().revoked_at)
