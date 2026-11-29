from django.apps import AppConfig


class ApiConfig(AppConfig):
    name = 'api'

    def ready(self):
        from . import signals  # noqa: F401  (registra os avisos em tempo real)
