
# SCRUM-28
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import User
from .permissions import roles
from .forms import RegistrationForm
from django.conf import settings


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


# SCRUM-8: Customer Account Registration
def register(request):
    if request.method == "POST":
        form = RegistrationForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect(settings.LOGIN_URL)

    else:
        form = RegistrationForm()

    return render(request, "accounts/register.html", {"form": form})
