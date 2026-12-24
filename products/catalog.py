"""SCRUM-12: public product pages and read-only API."""
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny

from . import services

PAGE_SIZE = 12


def product_list(request):
    page = Paginator(services.search_products(request.GET), PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "products/catalog.html", {
        "page": page, "categories": services.visible_categories()})


def product_detail(request, pk):
    product = get_object_or_404(services.visible_products(), pk=pk)
    return render(request, "products/detail.html", {"product": product})


class ProductSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="category.name")
    in_stock = serializers.SerializerMethodField()

    class Meta:
        model = services.Product
        # Catalog results show availability. Only the detail view includes the count.
        fields = ["id", "name", "description", "price", "image_url", "category", "in_stock"]

    def get_in_stock(self, product):
        return product.quantity > 0


class ProductDetailSerializer(ProductSerializer):
    class Meta(ProductSerializer.Meta):
        fields = ProductSerializer.Meta.fields + ["quantity"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = services.Category
        fields = ["id", "name"]


class Pages(PageNumberPagination):
    page_size = PAGE_SIZE


class ProductListAPI(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = ProductSerializer
    pagination_class = Pages

    def get_queryset(self):
        return services.search_products(self.request.query_params)  # SCRUM-13


class ProductDetailAPI(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = ProductDetailSerializer

    def get_queryset(self):
        return services.visible_products()


class CategoryListAPI(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = CategorySerializer

    def get_queryset(self):
        return services.visible_categories()
