from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from cabinet.models import Membership, Organization


class Command(BaseCommand):
    help = "Создать демо-организацию и пользователей специалист/руководитель"

    def handle(self, *args, **options):
        org, _ = Organization.objects.get_or_create(slug="demo", defaults={"name": "Демо-организация"})
        users = [
            ("specialist", "siteloom-demo", "specialist"),
            ("manager", "siteloom-demo", "manager"),
            ("admin", "siteloom-demo", "admin"),
        ]
        for username, password, role in users:
            user, created = User.objects.get_or_create(username=username, defaults={"is_staff": False, "is_superuser": False})
            user.is_staff = False
            user.is_superuser = False
            user.set_password(password)
            user.save()
            Membership.objects.update_or_create(user=user, defaults={"organization": org, "role": role})
        self.stdout.write("Демо-пользователи: specialist / manager / admin, пароль siteloom-demo")
