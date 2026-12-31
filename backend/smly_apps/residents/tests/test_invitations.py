import datetime as dt

from django.utils import timezone

from smly.constants import Roles
from smly_apps.residents.models import Invitation
from smly_apps.residents.tests.base import USERS, ResidentTestCase
from smly_apps.staff.models import Staff
from smly_apps.testsupport.factories import make_user

URL = f"{USERS}invitations/"
MINE = f"{USERS}my-invitations/"


class InvitationTestCase(ResidentTestCase):
    def invite(self, kind: str = "resident", phone: str = "9400000001", user=None, expected: int = 201, **extra):
        body = {"kind": kind, "name": "Invitee", "phone": phone, **extra}
        if kind == "resident":
            body = {"flat_id": self.flat.pk, "relation": "owner", "lives_here": True, **body}
        return self.data(self.call(user or self.admin, "post", URL, body), expected)

    def invitee(self, phone: str = "9400000001", verified: bool = True):
        return make_user(phone, phone_verified_at=timezone.now() if verified else None)

    def accept(self, user, invitation: dict, expected: int = 200):
        return self.data(self.call(user, "post", f"{URL}{invitation['invitationId']}/accept/"), expected)

    def later(self, invitation: dict, **fields):
        Invitation.objects.filter(pk=invitation["invitationId"]).update(**fields)


class AcceptTests(InvitationTestCase):
    def test_nothing_is_given_until_accepted(self):
        invitation = self.invite()
        user = self.invitee()
        self.assertEqual(self.current(), 0)
        self.assertEqual(self.roles("9400000001"), [])
        mine = self.data(self.call(user, "get", MINE))
        self.assertEqual([row["invitationId"] for row in mine], [invitation["invitationId"]])
        self.assertEqual(self.accept(user, invitation)["status"], "accepted")
        self.assertEqual(self.roles("9400000001"), [Roles.owner])
        self.accept(user, invitation, 404)

    def test_only_the_proven_holder_may_accept(self):
        invitation = self.invite()
        self.accept(self.nobody, invitation, 404)
        unproven = self.invitee(verified=False)
        self.assertEqual(self.data(self.call(unproven, "get", MINE)), [])
        self.accept(unproven, invitation, 404)
        self.assertEqual(self.current(), 0)

    def test_expired_and_revoked(self):
        user = self.invitee()
        first = self.invite()
        self.later(first, expires_at=timezone.now() - dt.timedelta(minutes=1))
        self.accept(user, first, 404)
        listed = self.data(self.call(self.admin, "get", f"{URL}?filter_key=status&filter_value=expired"))
        self.assertEqual(listed["totalCount"], 1)
        second = self.invite()
        self.data(self.call(self.admin, "post", f"{URL}{second['invitationId']}/revoke/"))
        self.accept(user, second, 404)

    def test_family_and_staff(self):
        resident = self.add("9200000001")["residentId"]
        me = self.user_of("9200000001")
        family = self.invite("family", user=me, flat_id=self.flat.pk, can_pay_bills=True)
        user = self.invitee()
        self.accept(user, family)
        self.assertEqual(self.roles("9400000001"), [Roles.family_member])
        guard = self.invite("staff", "9400000002", society_id=self.green.pk, staff_type="guard")
        self.accept(self.invitee("9400000002"), guard)
        self.assertEqual(self.roles("9400000002"), [Roles.guard])
        self.assertEqual(Staff.objects.get().name, "Invitee")
        late = self.invite("family", "9400000003", resident_id=resident, flat_id=self.flat.pk)
        self.data(self.call(self.admin, "delete", f"{USERS}residents/{resident}/"))
        self.accept(self.invitee("9400000003"), late, 409)


class ManagementTests(InvitationTestCase):
    def test_who_may_invite(self):
        for user in (self.guard, self.owner):
            self.invite(user=user, expected=404)
        self.invite(user=self.nobody, expected=403)
        self.invite(user=self.blue_admin, expected=404)
        self.invite("staff", user=self.blue_admin, expected=404, society_id=self.green.pk, staff_type="guard")
        self.invite("family", expected=400, flat_id=self.flat.pk)
        self.invite("staff", expected=400)

    def test_a_resident_sees_only_their_own_family_invitations(self):
        self.add("9200000001")
        self.add("9200000002", self.second)
        me, neighbour = self.user_of("9200000001"), self.user_of("9200000002")
        self.invite("resident", "9400000009", flat_id=self.second.pk)
        mine = self.invite("family", user=me, flat_id=self.flat.pk)
        self.invite("family", "9400000002", me, 404, flat_id=self.second.pk)
        self.assertEqual(self.data(self.call(me, "get", URL))["totalCount"], 1)
        self.assertEqual(self.data(self.call(neighbour, "get", URL))["totalCount"], 0)
        for user in (neighbour, self.blue_admin):
            self.data(self.call(user, "post", f"{URL}{mine['invitationId']}/revoke/"), 404)
        self.data(self.call(me, "post", f"{URL}{mine['invitationId']}/revoke/"))

    def test_duplicates_and_limits(self):
        first = self.invite()
        self.invite(expected=409)
        resend = f"{URL}{first['invitationId']}/resend/"
        self.data(self.call(self.admin, "post", resend), 429)
        self.later(first, sent_at=timezone.now() - dt.timedelta(minutes=2))
        self.data(self.call(self.admin, "post", resend))
        self.later(first, send_count=5)
        self.data(self.call(self.admin, "post", f"{URL}{first['invitationId']}/revoke/"))
        self.invite(expected=429)
        self.data(self.call(self.admin, "post", resend), 409)

    def test_an_existing_account_is_not_revealed(self):
        make_user("9400000001", name="Real Name", email="real@example.com")
        data = self.invite()
        self.assertEqual((data["name"], data["identifier"]), ("Invitee", "+919400000001"))
        self.assertNotIn("Real Name", str(data))
