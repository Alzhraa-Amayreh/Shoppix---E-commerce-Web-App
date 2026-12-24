"""Private order updates for customers and stock alerts for admins."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from .models import User


def can_open_inbox(user):
    return user.is_authenticated and user.role in (User.Role.CUSTOMER, User.Role.ADMIN)


class HasInbox(BasePermission):
    def has_permission(self, request, view):
        return can_open_inbox(request.user)


@never_cache
@login_required
@require_GET
def page(request):
    if not can_open_inbox(request.user):
        raise PermissionDenied
    return render(request, "notifications.html")


@never_cache
@api_view(["GET"])
@permission_classes([HasInbox])
def notifications(request):
    # SCRUM-27: inventory alerts are addressed to each admin separately.
    # An admin never lists or updates another user's inbox.
    inbox = request.user.notification_set.order_by("-pk")
    pager = PageNumberPagination()
    pager.page_size = 20
    page = pager.paginate_queryset(inbox, request)
    return pager.get_paginated_response([
        {"id": notice.pk, "message": notice.message, "is_read": notice.is_read,
         "read_url": reverse("notification_read", args=[notice.pk])}
        for notice in page
    ])


@api_view(["PATCH"])
@permission_classes([HasInbox])
def mark_read(request, pk):
    if pk >= 2**63:
        raise Http404
    notice = get_object_or_404(request.user.notification_set, pk=pk)
    if not notice.is_read:
        notice.is_read = True
        notice.save(update_fields=["is_read"])
    return Response({"id": pk, "is_read": True})
