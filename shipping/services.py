from .models import Shipment


def request_delivery(order):
    # mock of the external company; replace with its API call if you get one
    return Shipment.objects.get_or_create(order=order, defaults={"tracking_number": f"SHX-{order.pk}"})[0]
