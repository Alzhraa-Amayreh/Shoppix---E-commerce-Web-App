from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'

    def ready(self):
        from . import notifications  # noqa: F401  Register order confirmation events.
