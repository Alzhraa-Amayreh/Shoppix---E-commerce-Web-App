"""Create the first administrator from ADMIN_EMAIL and ADMIN_PASSWORD."""
import os

from django.core.management.base import BaseCommand

from accounts.models import User


class Command(BaseCommand):
    def handle(self, *args, **options):
        email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        password = os.environ.get("ADMIN_PASSWORD", "")
        if not email or not password or User.objects.filter(email__iexact=email).exists():
            return
        User.objects.create_superuser(email, email, password, role=User.Role.ADMIN)
        self.stdout.write("Administrator created.")
