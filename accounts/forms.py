import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from . import lockout
from .models import User


class RegistrationForm(forms.ModelForm):
    full_name = forms.CharField(
        max_length=150,
        label="Full Name"
    )

    # SCRUM-8: only customer registration requires a phone number.
    phone = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )

    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(),
        validators=[validate_password]
    )

    confirm_password = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput()
    )

    class Meta:
        model = User
        fields = ["email", "phone"]

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        # Accept area codes in parentheses and preserve the customer's formatting.
        number = re.sub(r"\((\d+)\)", r"\1", phone)
        if not re.fullmatch(r"\+?\d(?:[ -]?\d){6,14}", number):
            raise forms.ValidationError("Enter a phone number with 7 to 15 digits.")
        return phone

    def clean_full_name(self):
        full_name = self.cleaned_data["full_name"].strip()

        if not full_name:
            raise forms.ValidationError(
                "Please enter your full name."
            )

        return full_name

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email already exists."
            )

        return email

    def clean(self):
        cleaned_data = super().clean()

        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            self.add_error(
                "confirm_password",
                "Passwords do not match."
            )

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)

        full_name = self.cleaned_data["full_name"].strip()
        name_parts = full_name.split(maxsplit=1)

        user.first_name = name_parts[0]
        user.last_name = name_parts[1] if len(name_parts) > 1 else ""
        user.username = self.cleaned_data["email"]
        user.role = User.Role.CUSTOMER
        user.set_password(self.cleaned_data["password"])

        if commit:
            user.save()

        return user


# SCRUM-9: log in with email, with protection against password guessing
class EmailLoginForm(AuthenticationForm):
    username = forms.CharField(label="Email")

    def clean(self):
        identifier = self.cleaned_data.get("username", "").strip()
        ip = self.request.META.get("REMOTE_ADDR", "") if self.request else ""
        key = lockout.make_key(identifier, ip)

        if lockout.is_locked(key):
            raise forms.ValidationError("Too many failed attempts. Try again in 15 minutes.")

        # Staff accounts may have a username that differs from their email.
        user = User.objects.filter(email__iexact=identifier).first()
        if user:
            self.cleaned_data["username"] = user.username

        try:
            cleaned = super().clean()
        except forms.ValidationError:
            lockout.record_failure(key)
            raise

        lockout.reset(key)
        return cleaned


# SCRUM-11: customers edit their own details (never their role or status)
class ProfileForm(forms.ModelForm):
    current_password = forms.CharField(
        label="Current password (only needed to change email)",
        widget=forms.PasswordInput(), required=False)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.old_email = self.instance.email
        self.fields["first_name"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        email = data.get("email")
        if email and email != self.old_email.lower():
            if not self.instance.check_password(data.get("current_password", "")):
                self.add_error("current_password", "Enter your current password to change the email.")
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        # Registered customers use their email as username: keep both in step.
        if user.username.lower() == self.old_email.lower():
            user.username = user.email
        if commit:
            user.save()
        return user
