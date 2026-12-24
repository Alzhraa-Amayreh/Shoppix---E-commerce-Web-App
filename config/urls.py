
from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import include, path
from django.views.generic import TemplateView

from accounts import api as accounts_api
from accounts.views import LoginPage, register
from reports.views import sales

from shipping.views import webhook

urlpatterns = [
    path("admin/", admin.site.urls),

    # SCRUM-8 and SCRUM-9: customer account pages
    path("", TemplateView.as_view(template_name="home.html"), name="home"),
    path("register/", register, name="register"),
    path("login/", LoginPage.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),

    # SCRUM-9: authentication API
    path("api/auth/login/", accounts_api.LoginAPI.as_view(), name="api_login"),
    path("api/auth/logout/", accounts_api.LogoutAPI.as_view(), name="api_logout"),
    path("", include("orders.urls")),
    path("api/shipping/webhook/", webhook),
    path("manage/products/", include("products.urls")),
    path("manage/users/", include("accounts.urls")),
    path("manage/reports/", sales, name="sales_report"),
]
