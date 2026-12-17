from django.urls import path

from . import views

urlpatterns = [
    path("", views.product_list, name="manage_products"),
    path("new/", views.product_edit, name="product_new"),
    path("<int:pk>/", views.product_edit, name="product_edit"),
    path("<int:pk>/deactivate/", views.deactivate, name="product_deactivate"),
    path("categories/new/", views.category_edit, name="category_new"),
    path("categories/<int:pk>/", views.category_edit, name="category_edit"),
]
