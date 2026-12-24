from django.urls import path

from . import checkout, views

urlpatterns = [
    path("checkout/", checkout.page, name="checkout"),
    path("api/checkout/", checkout.preview, name="api_checkout"),
    path("api/orders/", checkout.place, name="api_place_order"),
    path("orders/<int:pk>/", views.tracking, name="tracking"),
    path("manage/orders/", views.manage, name="manage_orders"),
    path("manage/orders/<int:pk>/status/", views.update_status, name="update_status"),
]
