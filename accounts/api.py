"""REST API for customer accounts."""
from django.contrib.auth import login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .forms import EmailLoginForm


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
