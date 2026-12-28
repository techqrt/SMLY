from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.accounts.identifiers import normalize_email, normalize_phone
from smly_apps.common.models import ActiveModel


class UserManager(BaseUserManager):
    def create_user(self, phone: str | None = None, email: str | None = None, password: str | None = None, **extra):
        if not (phone or email):
            raise ValueError("A user needs a phone number or an email address")
        user = self.model(phone=phone, email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone: str | None = None, password: str | None = None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self.create_user(phone=phone, password=password, **extra)


class User(AbstractBaseUser, PermissionsMixin, ActiveModel):
    """One login per person. Roles and societies live in `access.Membership`."""

    phone = models.CharField(max_length=20, null=True, blank=True, unique=True)
    email = models.EmailField(null=True, blank=True)
    name = models.CharField(max_length=150, blank=True, default="")
    is_staff = models.BooleanField(default=False)
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS: list = []

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(Lower("email"), name="users_email_unique"),
            models.CheckConstraint(
                condition=Q(phone__isnull=False) | Q(email__isnull=False), name="users_phone_or_email"
            ),
        ]

    def __str__(self) -> str:
        return self.phone or self.email or f"user {self.pk}"

    def save(self, *args, **kwargs) -> None:
        self.phone = normalize_phone(self.phone)
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)

    @classmethod
    def normalize_username(cls, username: str | None) -> str | None:
        return normalize_phone(username)

    @staticmethod
    def get_by_identifier(identifier: str) -> "User | None":
        field = "email" if "@" in identifier else "phone"
        return User.objects.filter(**{field: identifier}).first()
