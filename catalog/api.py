from rest_framework import serializers, viewsets
from .models import Product


class ProductSerializer(serializers.ModelSerializer):
    category_code = serializers.CharField(source="category.code", read_only=True)

    class Meta:
        model = Product
        fields = ("id", "category", "category_code", "title_ru", "title_cn", "hs_code", "unit", "moq", "photo_url")


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related("category", "supplier_company").order_by("id")
    serializer_class = ProductSerializer
