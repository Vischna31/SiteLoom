from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from cabinet.models import AuditJob, Membership
from cabinet.services import new_public_id, run_job


CASES = [
    ("edu_center", "edu_02_contradicted"),
    ("ecommerce", "shop_01_confirmed"),
    ("housing_demo", "housing_01_confirmed"),
]


class Command(BaseCommand):
    help = "Прогнать вымышленные фикстуры, чтобы в демо сразу были готовые отчёты"

    def handle(self, *args, **options):
        user = User.objects.get(username="specialist")
        membership = Membership.objects.get(user=user)
        for profile_id, fixture_id in CASES:
            if AuditJob.objects.filter(fixture_id=fixture_id, status__in=["completed", "completed_with_gaps"]).exists():
                continue
            job = AuditJob.objects.create(
                public_id=new_public_id(),
                organization=membership.organization,
                created_by=user,
                profile_id=profile_id,
                profile_version="1.0.0",
                target_url=f"fixture://{fixture_id}",
                mode="fixture",
                fixture_id=fixture_id,
                note="Демо на вымышленных материалах",
            )
            run_job(job.id)
            job.refresh_from_db()
            self.stdout.write(f"{fixture_id}: {job.status} {job.public_id}")
