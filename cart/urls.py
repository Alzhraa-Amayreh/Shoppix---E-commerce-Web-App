from django.urls import path

from . import api, views

urlpatterns = [
    path("cart/", views.detail, name="cart"),
    path("api/cart/", api.cart, name="api_cart"),
    path("api/cart/items/", api.add, name="api_cart_add"),
    path("api/cart/items/<int:pk>/", api.item, name="api_cart_item"),
]
