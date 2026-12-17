from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def roles(*allowed):
    def decorator(view):
        @login_required
        def wrapper(request, *args, **kwargs):
            if not (request.user.is_superuser or request.user.role in allowed):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
