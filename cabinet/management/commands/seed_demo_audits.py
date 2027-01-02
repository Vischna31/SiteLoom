from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from cabinet.accounts import seed_demo_reports


class Command(BaseCommand):
    help = "Прогнать вымышленные фикстуры, чтобы в демо сразу были готовые отчёты"

    def handle(self, *args, **options):
        user = User.objects.get(username="specialist")
        for job in seed_demo_reports(user):
            self.stdout.write(f"{job.fixture_id}: {job.status} {job.public_id}")
