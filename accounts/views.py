
# SCRUM-28
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import User
from .permissions import roles
from .forms import EmailLoginForm, ProfileForm, RegistrationForm
from django.contrib import messages


class StaffUserForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username", "email", "phone", "role"]


@roles("ADMIN")
def users(request):
    form = StaffUserForm(request.POST or None)
    if form.is_valid():
        form.save()
        return redirect("manage_users")
    return render(request, "accounts/users.html", {"users": User.objects.all(), "form": form})


@require_POST
@roles("ADMIN")
def toggle(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user != request.user:
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
    return redirect("manage_users")


# SCRUM-9: Secure login (logout uses Django's built-in LogoutView)
class LoginPage(LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True


# SCRUM-8: Customer Account Registration
def register(request):
    if request.method == "POST":
        form = RegistrationForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(request, "Account created. You can log in now.")
            return redirect("login")

    else:
        form = RegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


# SCRUM-11: Customer Profile Management
@login_required
def profile(request):
    # A fresh copy, so invalid input does not change request.user in the page.
    user = User.objects.get(pk=request.user.pk)
    form = ProfileForm(request.POST or None, instance=user)
    if form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("profile")
    return render(request, "accounts/profile.html", {"form": form})
