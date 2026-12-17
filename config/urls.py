
from django.contrib import admin
from django.urls import include, path

from shipping.views import webhook

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("orders.urls")),
    path("api/shipping/webhook/", webhook),
    path("manage/products/", include("products.urls")),
    path("manage/users/", include("accounts.urls")),
]
