"""REST API for customer accounts."""
from django.contrib.auth import login, logout
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_decode
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .forms import EmailLoginForm
from .models import User


# SCRUM-9
@method_decorator(csrf_protect, name="post")  # DRF skips CSRF for anonymous users
class LoginAPI(APIView):
    permission_classes = [AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        """Call this first to receive the CSRF cookie."""
        return Response(status=204)

    def post(self, request):
        form = EmailLoginForm(request._request, data={
            "username": request.data.get("email", ""),
            "password": request.data.get("password", ""),
        })
        if not form.is_valid():
            return Response({"errors": form.errors}, status=400)
        login(request._request, form.get_user())
        user = form.get_user()
        return Response({"id": user.pk, "email": user.email, "role": user.role})


class LogoutAPI(APIView):
    def post(self, request):
        logout(request._request)
        return Response(status=204)


# SCRUM-10
class PasswordResetAPI(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        form = PasswordResetForm({"email": request.data.get("email", "")})
        if not form.is_valid():
            return Response({"errors": form.errors}, status=400)
        form.save(request=request._request, email_template_name="accounts/password_reset_email.txt")
        # Same answer for unknown emails, so nobody can discover who has an account.
        return Response({"detail": "If the account exists, a reset link was sent."})


class PasswordResetConfirmAPI(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            user = User.objects.get(pk=urlsafe_base64_decode(str(request.data.get("uid", ""))).decode())
        except (ValueError, User.DoesNotExist):
            user = None
        if not user or not default_token_generator.check_token(user, request.data.get("token", "")):
            return Response({"detail": "Invalid or expired link."}, status=400)
        password = request.data.get("password", "")
        form = SetPasswordForm(user, {"new_password1": password, "new_password2": password})
        if not form.is_valid():
            return Response({"errors": form.errors}, status=400)
        form.save()
        return Response({"detail": "Password changed."})
