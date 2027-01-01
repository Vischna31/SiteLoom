from django.apps import AppConfig


class CabinetConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "cabinet"
    verbose_name = "Кабинет SiteLoom"

    def ready(self):
        from django.conf import settings

        if getattr(settings, "SITELOOM_INLINE_WORKER", False):
            from cabinet.worker import start_inline_worker

            start_inline_worker()
