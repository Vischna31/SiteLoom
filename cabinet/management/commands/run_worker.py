from django.core.management.base import BaseCommand

from cabinet.worker import loop


class Command(BaseCommand):
    help = "Фоновый обработчик очереди аудитов"

    def handle(self, *args, **options):
        self.stdout.write("Воркер SiteLoom запущен")
        loop()
