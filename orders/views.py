from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from accounts.permissions import roles
from . import repository
from .services import advance


@login_required
@require_GET
def history(request):
    if request.user.role != User.Role.CUSTOMER:
        raise PermissionDenied
    return render(request, "orders/history.html")


@login_required
@require_GET
def tracking(request, pk):  # SCRUM-23
    if request.user.role != User.Role.CUSTOMER:
        raise PermissionDenied
    if pk >= 2**63:
        raise Http404
    order = repository.customer_order(request.user, pk)
    if not order:
        raise Http404
    return render(request, "orders/tracking.html", {"order": order})


@roles("ADMIN", "MANAGER")
def manage(request):  # SCRUM-24
    return render(request, "orders/manage.html", {"orders": repository.all_orders()})


@require_POST
@roles("ADMIN", "MANAGER")
def update_status(request, pk):
    try:
        advance(pk, request.POST.get("status"))
    except repository.Order.DoesNotExist:
        raise Http404
    except ValueError as error:
        messages.error(request, str(error))
    return redirect("manage_orders")
