from django.contrib import admin
from .models import Category, Product

admin.site.register(Category)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("title_ru", "title_cn", "hs_code", "category", "supplier_company", "moq")
    search_fields = ("title_ru", "title_cn", "hs_code")
