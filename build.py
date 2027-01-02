"""Сборка опубликованного приложения: миграции, демо-данные, статика."""

import os

import django
from django.core.management import call_command


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "siteloom.settings")
    os.environ.setdefault("DJANGO_DEBUG", "0")
    os.environ.setdefault("SITELOOM_DEMO", "1")
    os.environ.setdefault("SITELOOM_INLINE_WORKER", "0")
    os.environ.setdefault("SITELOOM_PARSER_INLINE", "0")
    django.setup()
    call_command("migrate", interactive=False)
    call_command("collectstatic", interactive=False, verbosity=0)
    call_command("seed_demo")
    call_command("seed_demo_audits")
    call_command("seed_team")


if __name__ == "__main__":
    main()
