
from django.urls import path

from . import views

urlpatterns = [
    path("", views.users, name="manage_users"),
    path("<int:pk>/toggle/", views.toggle, name="toggle_user"),
]
