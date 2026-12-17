from django.urls import path

from . import views

urlpatterns = [
    path("orders/<int:pk>/", views.tracking, name="tracking"),
    path("manage/orders/", views.manage, name="manage_orders"),
    path("manage/orders/<int:pk>/status/", views.update_status, name="update_status"),
]
