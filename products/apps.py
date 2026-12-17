from django.apps import AppConfig


class ProductsConfig(AppConfig):
    name = 'products'

    def ready(self):
        from . import inventory  # noqa: F401  (connects the signal receiver)
