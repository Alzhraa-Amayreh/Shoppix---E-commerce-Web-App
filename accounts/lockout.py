"""SCRUM-9: temporary lock after repeated failed logins."""
from django.core.cache import cache

MAX_ATTEMPTS = 5
LOCK_SECONDS = 15 * 60


def make_key(identifier, ip):
    return f"login-fail:{identifier.strip().lower()}:{ip}".replace(" ", "")


def is_locked(key):
    return cache.get(key, 0) >= MAX_ATTEMPTS


def record_failure(key):
    cache.set(key, cache.get(key, 0) + 1, LOCK_SECONDS)


def reset(key):
    cache.delete(key)
