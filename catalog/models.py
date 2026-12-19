from django.db import models
from django.db.models import Q

from accounts.models import Company


class Category(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name_ru = models.CharField(max_length=120)
    name_cn = models.CharField(max_length=120)
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="children")

    class Meta:
        db_table = "categories"
        verbose_name = "Категория"
        verbose_name_plural = "Категории"

    def __str__(self):
        return f"{self.code} — {self.name_ru} / {self.name_cn}"


class Product(models.Model):
    supplier_company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    title_ru = models.CharField(max_length=200)
    title_cn = models.CharField(max_length=200)
    hs_code = models.CharField(max_length=16, blank=True)
    unit = models.CharField(max_length=12, default="шт.")
    moq = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    quality_grade = models.CharField(max_length=64, blank=True, default="")
    specs_ru = models.CharField(max_length=240, blank=True, default="")
    specs_cn = models.CharField(max_length=240, blank=True, default="")
    ref_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    ref_currency = models.CharField(max_length=3, default="CNY")
    lead_days = models.PositiveSmallIntegerField(null=True, blank=True)
    photo_url = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "products"
        constraints = [models.CheckConstraint(condition=Q(moq__gt=0), name="chk_products_moq_pos")]
        indexes = [models.Index(fields=["category", "supplier_company"])]
        verbose_name = "Товар"
        verbose_name_plural = "Товары"

    def __str__(self):
        return f"{self.title_ru} / {self.title_cn}"
