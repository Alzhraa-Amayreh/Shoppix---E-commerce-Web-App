# SCRUM-26 and SCRUM-27
from django.forms import modelform_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import roles
from .inventory import stock_changed
from .models import Category, Product

ProductForm = modelform_factory(Product, fields="__all__")
CategoryForm = modelform_factory(Category, fields="__all__")


def edit(request, form_class, pk):
    obj = get_object_or_404(form_class._meta.model, pk=pk) if pk else None
    form = form_class(request.POST or None, instance=obj)
    if form.is_valid():
        saved = form.save()
        if form_class is ProductForm:
            stock_changed.send(sender=Product, product=saved)
        return redirect("manage_products")
    return render(request, "form.html", {"form": form})


@roles("ADMIN")
def product_list(request):
    return render(request, "products/manage.html",
                  {"products": Product.objects.all(), "categories": Category.objects.all()})


@roles("ADMIN")
def product_edit(request, pk=None):
    return edit(request, ProductForm, pk)


@roles("ADMIN")
def category_edit(request, pk=None):
    return edit(request, CategoryForm, pk)


@require_POST
@roles("ADMIN")
def deactivate(request, pk):  # never delete (BR-16)
    Product.objects.filter(pk=pk).update(is_active=False)
    return redirect("manage_products")
