from django.core.management.base import BaseCommand

from cabinet.pipeline import write_demo_report


class Command(BaseCommand):
    help = "Офлайн-демо: прогон фикстуры и запись HTML/JSON отчёта"

    def add_arguments(self, parser):
        parser.add_argument("--case", default="edu_01_confirmed")

    def handle(self, *args, **options):
        path = write_demo_report(options["case"])
        self.stdout.write(f"Отчёт записан: {path}")
