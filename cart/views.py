from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.views.decorators.http import require_GET

from accounts.models import User


@login_required
@require_GET
def detail(request):
    if request.user.role != User.Role.CUSTOMER:
        raise PermissionDenied
    return render(request, "cart/detail.html")
