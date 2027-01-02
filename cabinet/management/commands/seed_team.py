from django.core.management.base import BaseCommand

from cabinet.team import ensure_team, issue_missing_invites


class Command(BaseCommand):
    help = "Создать общую команду и выпустить недостающие ссылки для установки пароля"

    def handle(self, *args, **options):
        ensure_team()
        issued = issue_missing_invites()
        self.stdout.write("Команда SiteLoom готова")
        for username, role, url in issued:
            self.stdout.write(f"INVITE {username} {role} {url}")
