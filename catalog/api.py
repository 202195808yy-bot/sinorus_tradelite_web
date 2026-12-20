from rest_framework import serializers, viewsets
from .models import Product


class ProductSerializer(serializers.ModelSerializer):
    category_code = serializers.CharField(source="category.code", read_only=True)
    category_name_ru = serializers.CharField(source="category.name_ru", read_only=True)
    category_name_cn = serializers.CharField(source="category.name_cn", read_only=True)
    parent_category_code = serializers.SerializerMethodField()
    parent_category_name_ru = serializers.SerializerMethodField()
    parent_category_name_cn = serializers.SerializerMethodField()
    supplier_name_ru = serializers.CharField(source="supplier_company.name_ru", read_only=True)
    supplier_name_cn = serializers.CharField(source="supplier_company.name_cn", read_only=True)
    photo_url = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = (
            "id",
            "category",
            "category_code",
            "category_name_ru",
            "category_name_cn",
            "parent_category_code",
            "parent_category_name_ru",
            "parent_category_name_cn",
            "supplier_company",
            "supplier_name_ru",
            "supplier_name_cn",
            "title_ru",
            "title_cn",
            "hs_code",
            "unit",
            "moq",
            "quality_grade",
            "specs_ru",
            "specs_cn",
            "ref_price",
            "ref_currency",
            "lead_days",
            "photo_url",
        )

    def _parent(self, obj):
        cat = getattr(obj, "category", None)
        if not cat:
            return None
        return cat.parent if cat.parent_id else cat

    def get_parent_category_code(self, obj):
        p = self._parent(obj)
        return p.code if p else ""

    def get_parent_category_name_ru(self, obj):
        p = self._parent(obj)
        return p.name_ru if p else ""

    def get_parent_category_name_cn(self, obj):
        p = self._parent(obj)
        return p.name_cn if p else ""

    def get_photo_url(self, obj):
        raw = (obj.photo_url or "").strip()
        if not raw:
            return ""
        if raw.startswith("/"):
            req = self.context.get("request")
            return req.build_absolute_uri(raw) if req else raw
        return raw


class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer

    def get_queryset(self):
        qs = Product.objects.select_related("category", "category__parent", "supplier_company").order_by("id")
        user = getattr(self.request, "user", None)
        if user and user.is_authenticated and getattr(user, "role_code", "") == "supplier" and user.company_id:
            qs = qs.filter(supplier_company_id=user.company_id)
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        if getattr(user, "role_code", "") == "supplier" and user.company_id:
            serializer.save(supplier_company=user.company)
        else:
            serializer.save()
