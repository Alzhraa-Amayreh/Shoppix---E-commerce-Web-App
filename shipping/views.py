import json

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from orders.services import advance
from .models import Shipment


@csrf_exempt
@require_POST
def webhook(request):  # SCRUM-25
    if request.headers.get("X-Api-Key") != settings.SHIPPING_API_KEY:
        return JsonResponse({"error": "Unauthorized"}, status=401)
    try:
        data = json.loads(request.body)
        shipment = Shipment.objects.select_related("order").get(tracking_number=data["tracking_number"])
        status = data["status"]
        if status not in ("InTransit", "Delivered"):
            raise ValueError("Invalid status")
        if status == "Delivered" and shipment.order.status != "Delivered":
            advance(shipment.order_id, "Delivered")
    except Shipment.DoesNotExist:
        return JsonResponse({"error": "Not found"}, status=404)
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Invalid data"}, status=400)
    shipment.status = status
    shipment.save(update_fields=["status"])
    return JsonResponse({"ok": True})
