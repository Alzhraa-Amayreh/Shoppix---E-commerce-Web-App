from django.db.models import Sum
from django.shortcuts import render

from accounts.permissions import roles
from orders.models import Order
from payments.models import Payment


@roles("ADMIN")
def sales(request):  # SCRUM-29
    total = Order.objects.filter(payment__status="Success").aggregate(t=Sum("total"))["t"] or 0
    return render(request, "reports/sales.html", {
        "total": total, "count": Order.objects.count(),
        "payments": Payment.objects.order_by("-id"),
    })
