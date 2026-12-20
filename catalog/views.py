import io
import logging
import os
import uuid

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import ProductForm
from .models import Category, Product, UploadedImage

logger = logging.getLogger(__name__)


def _compress_and_store_image(uploaded_file, user) -> str:
    """Resize/compress uploaded image, upload to GCS when GCS_BUCKET_NAME is set, else store in DB."""
    raw_bytes = uploaded_file.read()
    filename = os.path.basename(getattr(uploaded_file, "name", "") or "photo.jpg")[:255]
    content_type = (getattr(uploaded_file, "content_type", "") or "image/jpeg").lower()
    out_bytes = raw_bytes
    out_ext = os.path.splitext(filename)[1].lower() or ".jpg"

    try:
        from PIL import Image, ImageOps

        img = Image.open(io.BytesIO(raw_bytes))
        if getattr(img, "format", "").upper() != "GIF":
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
            if has_alpha:
                img.save(buf, format="PNG", optimize=True)
                content_type = "image/png"
                out_ext = ".png"
            else:
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.save(buf, format="JPEG", quality=85, optimize=True)
                content_type = "image/jpeg"
                out_ext = ".jpg"
            out_bytes = buf.getvalue()
    except Exception:
        # Fall back to original bytes if Pillow is unavailable or image format is non-standard
        pass

    bucket_name = getattr(settings, "GCS_BUCKET_NAME", "").strip()
    if bucket_name:
        try:
            from google.cloud import storage

            client = storage.Client()
            bucket = client.bucket(bucket_name)
            blob_name = f"catalog_photos/{uuid.uuid4().hex}{out_ext}"
            blob = bucket.blob(blob_name)
            blob.cache_control = "public, max-age=604800"
            blob.upload_from_string(out_bytes, content_type=content_type or "image/jpeg")
            base_url = getattr(settings, "GCS_PUBLIC_BASE_URL", "https://storage.googleapis.com").rstrip("/")
            return f"{base_url}/{bucket_name}/{blob_name}"
        except Exception as exc:
            logger.warning("GCS upload failed for bucket %s, falling back to DB storage: %s", bucket_name, exc)

    record = UploadedImage.objects.create(
        filename=filename,
        content_type=content_type or "image/jpeg",
        data=out_bytes,
        size_bytes=len(out_bytes),
        uploaded_by=user if getattr(user, "is_authenticated", False) else None,
    )
    return f"/media/db/{record.id}/"


class ProductListView(RoleRequiredMixin, View):
    """P-06: Bilingual product catalog with category filter, sort, ownership filter, and pagination."""
    allowed_roles = ("buyer", "supplier", "admin")
    template_name = "catalog/product_list.html"

    SORT_MAP = {
        "newest": "-created_at",
        "moq_asc": "moq",
        "title": "title_ru",
    }

    def get(self, request):
        parent_code = request.GET.get("parent", "").strip()
        cat_code = request.GET.get("category", "").strip()
        q = request.GET.get("q", "").strip()
        sort = request.GET.get("sort", "newest").strip()
        is_supplier = request.user.role_code == "supplier" and bool(request.user.company_id)
        mine = is_supplier or (request.GET.get("mine", "") == "1")

        order_by = self.SORT_MAP.get(sort, "-created_at")
        base_qs = Product.objects.select_related("category", "category__parent", "supplier_company")
        if is_supplier:
            base_qs = base_qs.filter(supplier_company_id=request.user.company_id)

        qs = base_qs.order_by(order_by, "-id")
        if parent_code:
            qs = qs.filter(Q(category__code=parent_code) | Q(category__parent__code=parent_code))
        if cat_code:
            qs = qs.filter(category__code=cat_code)
        if not is_supplier and mine and request.user.company_id:
            qs = qs.filter(supplier_company_id=request.user.company_id)
        if q:
            qs = qs.filter(
                Q(title_ru__icontains=q)
                | Q(title_cn__icontains=q)
                | Q(hs_code__icontains=q)
                | Q(supplier_company__name_ru__icontains=q)
                | Q(supplier_company__name_cn__icontains=q)
            )

        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))

        if is_supplier:
            cid = request.user.company_id
            direct_filter = Q(products__supplier_company_id=cid)
            child_filter = Q(children__products__supplier_company_id=cid)
        else:
            direct_filter = None
            child_filter = None

        parent_categories = list(
            Category.objects.filter(parent__isnull=True)
            .annotate(
                direct_count=Count("products", filter=direct_filter, distinct=True),
                child_count=Count("children__products", filter=child_filter, distinct=True),
            )
            .order_by("code")
        )
        for pc in parent_categories:
            pc.total_count = pc.direct_count + pc.child_count

        sub_qs = Category.objects.filter(parent__isnull=False)
        if parent_code:
            sub_qs = sub_qs.filter(parent__code=parent_code)
        categories = sub_qs.annotate(
            product_count=Count("products", filter=direct_filter, distinct=True)
        ).order_by("code")

        return render(
            request,
            self.template_name,
            {
                "products": page_obj,
                "page_obj": page_obj,
                "total_products": paginator.count,
                "all_products_count": base_qs.count(),
                "parent_categories": parent_categories,
                "categories": categories,
                "active_parent": parent_code,
                "active_cat": cat_code,
                "sort": sort,
                "mine": mine,
                "is_supplier_scoped": is_supplier,
                "q": q,
            },
        )


class ProductEditView(RoleRequiredMixin, View):
    """P-07: Create or edit catalog product (Supplier / Admin)."""
    allowed_roles = ("supplier", "admin")
    template_name = "catalog/product_form.html"

    def _get_product_or_403(self, request, pk):
        if not pk:
            if request.user.role_code != "supplier":
                raise PermissionDenied("Добавлять новые товары в каталог может только поставщик.")
            return None
        instance = get_object_or_404(Product, pk=pk)
        if request.user.role_code == "supplier" and instance.supplier_company_id != request.user.company_id:
            raise PermissionDenied("Можно редактировать только товары своей компании.")
        return instance

    def get(self, request, pk=None):
        from procurement.views import get_request_lang, localize_unit_for_lang

        instance = self._get_product_or_403(request, pk)
        initial = {}
        if instance and instance.unit:
            initial["unit"] = localize_unit_for_lang(instance.unit, get_request_lang(request))
        return render(
            request,
            self.template_name,
            {"form": ProductForm(instance=instance, initial=initial), "product": instance},
        )

    def post(self, request, pk=None):
        instance = self._get_product_or_403(request, pk)
        form = ProductForm(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            obj = form.save(commit=False)
            uploaded = form.cleaned_data.get("photo_file")
            if uploaded:
                obj.photo_url = _compress_and_store_image(uploaded, request.user)
            if not obj.supplier_company_id:
                obj.supplier_company = request.user.company
            obj.save()
            messages.success(request, "Карточка товара сохранена. / 商品信息已保存。")
            return redirect("catalog:list")
        return render(request, self.template_name, {"form": form, "product": instance})


class UploadedImageServeView(View):
    """Serve DB-persisted product images at /media/db/<uuid>/ with long-lived HTTP caching."""

    def get(self, request, pk):
        img = get_object_or_404(UploadedImage, pk=pk)
        resp = HttpResponse(bytes(img.data), content_type=img.content_type or "image/jpeg")
        resp["Cache-Control"] = "public, max-age=604800"
        return resp


class ProductDeleteView(RoleRequiredMixin, View):
    """Delete a catalog product (only owning Supplier or Admin)."""
    allowed_roles = ("supplier", "admin")

    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        if request.user.role_code == "supplier" and product.supplier_company_id != request.user.company_id:
            raise PermissionDenied("Можно удалять только товары своей компании.")
        title = product.title_ru
        product.delete()
        messages.info(request, f"Товар «{title}» удалён из каталога. / 商品「{title}」已删除。")
        return redirect("catalog:list")
