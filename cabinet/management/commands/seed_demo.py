import os

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from cabinet.models import Membership, Organization


class Command(BaseCommand):
    help = "Создать демо-организацию и пользователей без общего пароля в коде"

    def handle(self, *args, **options):
        org, _ = Organization.objects.get_or_create(slug="demo", defaults={"name": "Демо-организация"})
        password = os.environ.get("SITELOOM_DEMO_PASSWORD", "").strip()
        users = [
            ("specialist", "specialist"),
            ("manager", "manager"),
            ("admin", "admin"),
        ]
        for username, role in users:
            user, _created = User.objects.get_or_create(
                username=username,
                defaults={"is_staff": False, "is_superuser": False},
            )
            user.is_staff = False
            user.is_superuser = False
            if password:
                user.set_password(password)
            else:
                user.set_unusable_password()
            user.save()
            Membership.objects.update_or_create(user=user, defaults={"organization": org, "role": role})
        self.stdout.write("Демо-пользователи созданы без пароля в исходниках")
