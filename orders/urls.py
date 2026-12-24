from django.urls import path

from payments import views as payments
from . import checkout, order_requests, request_decisions, views

urlpatterns = [
    path("orders/<int:pk>/payment/", payments.payment_page, name="payment"),
    path("api/orders/<int:pk>/payment/", payments.pay, name="api_payment"),
    path("checkout/", checkout.page, name="checkout"),
    path("api/checkout/", checkout.preview, name="api_checkout"),
    path("api/orders/", checkout.place, name="api_place_order"),
    path("orders/", views.history, name="order_history"),
    path("api/orders/history/", order_requests.history, name="api_order_history"),
    path("api/orders/<int:pk>/requests/", order_requests.requests, name="api_order_requests"),
    path("orders/<int:pk>/", views.tracking, name="tracking"),
    path("api/manage/order-requests/", request_decisions.pending, name="pending_requests"),
    path("api/manage/order-requests/<int:pk>/", request_decisions.decide, name="decide_request"),
    path("manage/orders/", views.manage, name="manage_orders"),
    path("manage/orders/<int:pk>/status/", views.update_status, name="update_status"),
]
