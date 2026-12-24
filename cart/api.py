from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from accounts.models import User
from . import services


class IsCustomer(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.Role.CUSTOMER


def payload(request):
    if not isinstance(request.data, dict):
        raise ValidationError({"detail": "Send a JSON object."})
    return request.data


@api_view(["GET"])
@permission_classes([IsCustomer])
def cart(request):
    return Response(services.snapshot(request.user))


@api_view(["POST"])
@permission_classes([IsCustomer])
def add(request):
    data = payload(request)
    try:
        created = services.add_item(request.user, data.get("product_id"), data.get("quantity", 1))
    except services.CartError as error:
        return Response({"detail": str(error)}, status=400)
    return Response(services.snapshot(request.user), status=201 if created else 200)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsCustomer])
def item(request, pk):
    if pk >= 2**63:
        return Response({"detail": "Item not found."}, status=404)
    if request.method == "DELETE":
        services.remove_item(request.user, pk)
    else:
        try:
            services.set_quantity(request.user, pk, payload(request).get("quantity"))
        except services.CartError as error:
            return Response({"detail": str(error)}, status=400)
    return Response(services.snapshot(request.user))
