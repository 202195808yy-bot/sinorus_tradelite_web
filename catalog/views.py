from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import ProductForm
from .models import Category, Product


class ProductListView(RoleRequiredMixin, View):
    """P-06: Bilingual product catalog."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "catalog/product_list.html"

    def get(self, request):
        cat_code = request.GET.get("category", "")
        qs = Product.objects.select_related("category", "supplier_company").order_by("-created_at")
        if cat_code:
            qs = qs.filter(category__code=cat_code)
        return render(
            request,
            self.template_name,
            {"products": qs[:50], "categories": Category.objects.all(), "active_cat": cat_code},
        )


class ProductEditView(RoleRequiredMixin, View):
    """P-07: Create or edit catalog product (Supplier / Admin)."""
    allowed_roles = ("supplier", "admin")
    template_name = "catalog/product_form.html"

    def get(self, request, pk=None):
        instance = get_object_or_404(Product, pk=pk) if pk else None
        return render(request, self.template_name, {"form": ProductForm(instance=instance), "product": instance})

    def post(self, request, pk=None):
        instance = get_object_or_404(Product, pk=pk) if pk else None
        form = ProductForm(request.POST, instance=instance)
        if form.is_valid():
            obj = form.save(commit=False)
            if not obj.supplier_company_id:
                obj.supplier_company = request.user.company
            obj.save()
            messages.success(request, "Карточка товара сохранена.")
            return redirect("catalog:list")
        return render(request, self.template_name, {"form": form, "product": instance})
