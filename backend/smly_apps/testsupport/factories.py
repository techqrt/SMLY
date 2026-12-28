from smly_apps.access.models import Membership, Role
from smly_apps.accounts.models import User
from smly_apps.accounts.sessions import SessionService
from smly_apps.organizations.models import Organization, Society

PASSWORD = "Str0ng-test-pass!"


def make_user(phone: str, **extra) -> User:
    return User.objects.create_user(phone=phone, password=PASSWORD, **extra)


def access_token_for(user: User) -> str:
    return SessionService.start(user)["accessToken"]


def make_society(organization_name: str, code: str) -> Society:
    organization, _ = Organization.objects.get_or_create(name=organization_name)
    return Society.objects.create(organization=organization, name=f"Society {code}", code=code)


def make_member(user: User, role: str, society: Society | None = None, organization=None) -> Membership:
    return Membership.objects.create(
        user=user,
        role=Role.objects.get(code=role),
        society=society,
        organization=organization or society.organization,
    )
