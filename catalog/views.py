from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import ProductForm
from .models import Category, Product


class ProductListView(RoleRequiredMixin, View):
    """P-06: Bilingual product catalog with category filter and search."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "catalog/product_list.html"

    def get(self, request):
        cat_code = request.GET.get("category", "").strip()
        q = request.GET.get("q", "").strip()
        qs = Product.objects.select_related("category", "supplier_company").order_by("-created_at")
        if cat_code:
            qs = qs.filter(category__code=cat_code)
        if q:
            qs = qs.filter(
                Q(title_ru__icontains=q)
                | Q(title_cn__icontains=q)
                | Q(hs_code__icontains=q)
                | Q(supplier_company__name_ru__icontains=q)
                | Q(supplier_company__name_cn__icontains=q)
            )
        return render(
            request,
            self.template_name,
            {
                "products": qs[:50],
                "categories": Category.objects.all().order_by("code"),
                "active_cat": cat_code,
                "q": q,
            },
        )


class ProductEditView(RoleRequiredMixin, View):
    """P-07: Create or edit catalog product (Supplier / Admin)."""
    allowed_roles = ("supplier", "admin")
    template_name = "catalog/product_form.html"

    def _get_product_or_403(self, request, pk):
        if not pk:
            return None
        instance = get_object_or_404(Product, pk=pk)
        if request.user.role_code == "supplier" and instance.supplier_company_id != request.user.company_id:
            raise PermissionDenied("Можно редактировать только товары своей компании.")
        return instance

    def get(self, request, pk=None):
        instance = self._get_product_or_403(request, pk)
        return render(request, self.template_name, {"form": ProductForm(instance=instance), "product": instance})

    def post(self, request, pk=None):
        instance = self._get_product_or_403(request, pk)
        form = ProductForm(request.POST, instance=instance)
        if form.is_valid():
            obj = form.save(commit=False)
            if not obj.supplier_company_id:
                obj.supplier_company = request.user.company
            obj.save()
            messages.success(request, "Карточка товара сохранена. / 商品信息已保存。")
            return redirect("catalog:list")
        return render(request, self.template_name, {"form": form, "product": instance})
