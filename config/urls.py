
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LogoutView
from django.urls import include, path

from accounts import api as accounts_api, inbox
from accounts.views import LoginPage, profile, register
from products import catalog
from reviews.views import product_reviews
from reports.views import sales

from shipping.views import webhook

urlpatterns = [
    path("admin/", admin.site.urls),

    # SCRUM-8 and SCRUM-9: customer account pages

    # SCRUM-12: product catalog (public)
    path("", catalog.product_list, name="home"),
    path("products/<int:pk>/", catalog.product_detail, name="product_detail"),
    path("api/products/", catalog.ProductListAPI.as_view()),
    path("api/products/<int:pk>/", catalog.ProductDetailAPI.as_view()),
    path("api/categories/", catalog.CategoryListAPI.as_view()),
    path("api/products/<int:pk>/reviews/", product_reviews, name="product_reviews"),

    path("register/", register, name="register"),
    path("login/", LoginPage.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),

    # SCRUM-11: customer profile
    path("profile/", profile, name="profile"),
    path("api/profile/", accounts_api.ProfileAPI.as_view()),

    # SCRUM-19: customer notifications
    path("notifications/", inbox.page, name="notifications"),
    path("api/notifications/", inbox.notifications, name="api_notifications"),
    path("api/notifications/<int:pk>/read/", inbox.mark_read, name="notification_read"),

    # SCRUM-10: password reset pages
    path("password-reset/", auth_views.PasswordResetView.as_view(
        template_name="accounts/password_reset.html",
        email_template_name="accounts/password_reset_email.txt",
    ), name="password_reset"),
    path("password-reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/password_reset_sent.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="accounts/password_reset_confirm.html"), name="password_reset_confirm"),
    path("reset/complete/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/password_reset_complete.html"), name="password_reset_complete"),

    # SCRUM-10: password reset API
    path("api/auth/password-reset/", accounts_api.PasswordResetAPI.as_view()),
    path("api/auth/password-reset/confirm/", accounts_api.PasswordResetConfirmAPI.as_view()),

    # SCRUM-9: authentication API
    path("api/auth/login/", accounts_api.LoginAPI.as_view(), name="api_login"),
    path("api/auth/logout/", accounts_api.LogoutAPI.as_view(), name="api_logout"),
    path("", include("cart.urls")),
    path("", include("orders.urls")),
    path("api/shipping/webhook/", webhook),
    path("manage/products/", include("products.urls")),
    path("manage/users/", include("accounts.urls")),
    path("manage/reports/", sales, name="sales_report"),
]
