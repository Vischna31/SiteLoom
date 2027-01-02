from django.core.management.base import BaseCommand

from cabinet.storage import purge_expired_snapshots


class Command(BaseCommand):
    help = "Удалить снимки с истёкшим TTL"

    def handle(self, *args, **options):
        removed = purge_expired_snapshots()
        self.stdout.write(f"Удалено снимков: {removed}")
