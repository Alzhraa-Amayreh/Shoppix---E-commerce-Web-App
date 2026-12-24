from django.urls import path

from payments import views as payments
from . import checkout, views

urlpatterns = [
    path("orders/<int:pk>/payment/", payments.payment_page, name="payment"),
    path("api/orders/<int:pk>/payment/", payments.pay, name="api_payment"),
    path("checkout/", checkout.page, name="checkout"),
    path("api/checkout/", checkout.preview, name="api_checkout"),
    path("api/orders/", checkout.place, name="api_place_order"),
    path("orders/<int:pk>/", views.tracking, name="tracking"),
    path("manage/orders/", views.manage, name="manage_orders"),
    path("manage/orders/<int:pk>/status/", views.update_status, name="update_status"),
]
