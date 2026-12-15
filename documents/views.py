import hashlib
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from accounts.models import User
from comms.models import Notification
from core.permissions import RoleRequiredMixin, check_consent_blocked
from core.views import _scoped_orders
from orders.models import Order
from .forms import DocumentUploadForm
from .models import Document, DocumentType


class DocumentListView(LoginRequiredMixin, View):
    """M6 Global Document Center: filter by status/expiring, search across orders, paginated."""
    template_name = "documents/doc_list.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        status_filter = request.GET.get("status", "").strip()
        today = timezone.localdate()
        expiring_cutoff = today + timedelta(days=30)

        scoped_orders = _scoped_orders(request.user)
        qs = (
            Document.objects.filter(order__in=scoped_orders)
            .select_related("order", "doc_type", "shipment", "uploaded_by", "verified_by")
            .order_by("-uploaded_at")
        )

        if status_filter == "expiring":
            qs = qs.filter(expires_at__isnull=False, expires_at__lte=expiring_cutoff)
        elif status_filter in ("uploaded", "verified", "rejected"):
            qs = qs.filter(status=status_filter)

        if q:
            qs = qs.filter(
                Q(order__number__icontains=q)
                | Q(doc_type__code__icontains=q)
                | Q(doc_type__name_ru__icontains=q)
                | Q(doc_type__name_cn__icontains=q)
                | Q(file_hash__icontains=q)
            )

        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))
        for d in page_obj:
            d.is_expired = bool(d.expires_at and d.expires_at < today)
            d.is_expiring_soon = bool(d.expires_at and today <= d.expires_at <= expiring_cutoff)

        # Surface active orders that still lack required customs documents
        required_types = list(DocumentType.objects.filter(is_required=True).order_by("code"))
        required_count = len(required_types)
        incomplete_orders = []
        if required_count:
            active_orders = list(
                scoped_orders.exclude(status=Order.Status.CANCELLED)
                .select_related("buyer_company", "supplier_company")
                .order_by("-created_at")[:20]
            )
            if active_orders:
                present_by_order = {}
                for oid, dt_id in (
                    Document.objects.filter(order__in=active_orders)
                    .exclude(status="rejected")
                    .values_list("order_id", "doc_type_id")
                ):
                    present_by_order.setdefault(oid, set()).add(dt_id)
                for o in active_orders:
                    present_ids = present_by_order.get(o.id, set())
                    missing = [dt for dt in required_types if dt.id not in present_ids]
                    if missing:
                        incomplete_orders.append(
                            {
                                "order": o,
                                "present_count": required_count - len(missing),
                                "required_count": required_count,
                                "missing_types": missing,
                            }
                        )

        return render(
            request,
            self.template_name,
            {
                "docs": page_obj,
                "page_obj": page_obj,
                "total_docs": paginator.count,
                "active_status": status_filter,
                "q": q,
                "incomplete_orders": incomplete_orders,
                "can_upload_docs": request.user.role_code in ("buyer", "supplier", "logistics"),
            },
        )


class DocumentChecklistView(LoginRequiredMixin, View):
    """P-16: Order document package, completeness checklist & expiry alerts."""
    template_name = "documents/doc_checklist.html"

    def get(self, request, pk):
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        today = timezone.localdate()
        expiring_cutoff = today + timedelta(days=30)

        docs = list(order.documents.select_related("doc_type", "shipment", "uploaded_by", "verified_by").order_by("-uploaded_at"))
        for d in docs:
            d.is_expired = bool(d.expires_at and d.expires_at < today)
            d.is_expiring_soon = bool(d.expires_at and today <= d.expires_at <= expiring_cutoff)

        uploaded_ids = {d.doc_type_id for d in docs if d.status != "rejected"}
        verified_ids = {d.doc_type_id for d in docs if d.status == "verified"}
        required_types = list(DocumentType.objects.filter(is_required=True).order_by("code"))
        checklist = [
            {
                "type": dt,
                "present": dt.id in uploaded_ids,
                "verified": dt.id in verified_ids,
            }
            for dt in required_types
        ]
        present_count = sum(1 for item in checklist if item["present"])
        required_count = len(checklist)
        completeness_pct = int((present_count / required_count) * 100) if required_count else 100

        return render(
            request,
            self.template_name,
            {
                "order": order,
                "docs": docs,
                "checklist": checklist,
                "present_count": present_count,
                "required_count": required_count,
                "completeness_pct": completeness_pct,
            },
        )


class DocumentUploadView(RoleRequiredMixin, View):
    """P-17: Upload trade document with SHA-256 deduplication and customs verify/reject."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs")
    template_name = "documents/doc_upload.html"

    def get(self, request, pk):
        if request.user.role_code == "customs":
            raise PermissionDenied("Таможенный представитель проверяет документы, а не загружает их. / 报关代理专职审核单证，不直接上传商业单证。")
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        return render(request, self.template_name, {"order": order, "form": DocumentUploadForm(order=order)})

    def post(self, request, pk):
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)

        verify_id = request.POST.get("verify_doc_id")
        reject_id = request.POST.get("reject_doc_id")
        if not verify_id and not reject_id:
            if request.user.role_code == "customs":
                raise PermissionDenied("Таможенный представитель проверяет документы, а не загружает их. / 报关代理专职审核单证，不直接上传商业单证。")
            blocked = check_consent_blocked(request)
            if blocked:
                return blocked
        if verify_id or reject_id:
            if request.user.role_code != "customs":
                raise PermissionDenied("Проверять и отклонять документы может только таможенный представитель.")
            target_id = verify_id or reject_id
            doc = get_object_or_404(Document.objects.select_related("doc_type", "uploaded_by"), pk=target_id, order=order)
            if doc.uploaded_by_id == request.user.pk:
                messages.warning(request, "Нельзя проверять собственный документ (принцип разделения ролей). / 禁止审核自己上传的单证（职责分离原则）。")
                return redirect("orders:documents", pk=order.pk)
            if doc.status != "uploaded":
                messages.warning(request, "Статус этого документа уже зафиксирован. / 该单证已完成审核归档，不可重复变更状态。")
                return redirect("orders:documents", pk=order.pk)
            if verify_id and doc.expires_at and doc.expires_at < timezone.localdate():
                messages.warning(
                    request,
                    "Просроченный документ не может быть подтверждён — отклоните его и запросите обновлённую версию. / "
                    "该单证已过期，无法核验通过，请驳回并要求上传方提交有效版本。",
                )
                return redirect("orders:documents", pk=order.pk)
            doc.status = "verified" if verify_id else "rejected"
            doc.verified_by = request.user
            doc.verified_at = timezone.now()
            doc.save(update_fields=["status", "verified_by", "verified_at"])

            if doc.uploaded_by_id and doc.uploaded_by_id != request.user.pk:
                Notification.objects.create(
                    user=doc.uploaded_by,
                    order=order,
                    ntype="doc_verified" if verify_id else "doc_rejected",
                    title=f"Документ {doc.doc_type.code}: {'проверен' if verify_id else 'отклонён'} / 单证{'审核通过' if verify_id else '已驳回'}",
                    body=f"Заказ {order.number} — {doc.doc_type.name_ru}",
                )

            if verify_id:
                messages.success(request, f"Документ {doc.doc_type.code} подтверждён таможенным представителем. / 单证审核通过。")
            else:
                messages.warning(request, f"Документ {doc.doc_type.code} отклонён — требуется повторная загрузка. / 单证已驳回。")
            return redirect("orders:documents", pk=order.pk)

        form = DocumentUploadForm(request.POST, request.FILES, order=order)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.order = order
            doc.uploaded_by = request.user
            fobj = request.FILES.get("file")
            if fobj:
                raw = fobj.read()
                doc.file_hash = hashlib.sha256(raw).hexdigest()
                doc.size_kb = max(1, (len(raw) + 1023) // 1024)
                fobj.seek(0)
            else:
                doc.file_hash = hashlib.sha256(f"{order.pk}-{doc.doc_type_id}-{timezone.now().timestamp()}".encode()).hexdigest()
                doc.size_kb = 1

            if Document.objects.filter(order=order, doc_type=doc.doc_type, file_hash=doc.file_hash).exists():
                messages.warning(
                    request,
                    "Дубликат файла: документ с таким же SHA-256 уже загружен для этого заказа. / 检测到重复文件（SHA-256 哈希一致），已拦截重复上传。",
                )
                return redirect("orders:documents", pk=order.pk)

            doc.save()
            for broker in User.objects.filter(role__code="customs", is_active=True).exclude(pk=request.user.pk):
                Notification.objects.create(
                    user=broker,
                    order=order,
                    ntype="doc_uploaded",
                    title=f"Новый документ {doc.doc_type.code} на проверку / 新单证待审核 ({doc.doc_type.code})",
                    body=f"Заказ {order.number} — {doc.doc_type.name_ru}",
                )
            messages.success(request, "Документ успешно загружен (SHA-256 проверен). / 单证上传成功，已通知报关代理审核。")
            return redirect("orders:documents", pk=order.pk)

        return render(request, self.template_name, {"order": order, "form": form})


class DocumentDownloadView(LoginRequiredMixin, View):
    """Authenticated document download endpoint."""

    def get(self, request, pk):
        doc = get_object_or_404(Document.objects.filter(order__in=_scoped_orders(request.user)), pk=pk)
        if doc.file:
            try:
                return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.file.name.split("/")[-1])
            except FileNotFoundError as exc:
                raise Http404("Файл не найден на сервере.") from exc
        if doc.file_url:
            return redirect(doc.file_url)
        raise Http404("Файл отсутствует.")


class DocumentDeleteView(LoginRequiredMixin, View):
    """Delete unverified document (only uploader or Admin; verified docs are locked for audit)."""

    def post(self, request, pk):
        doc = get_object_or_404(Document.objects.select_related("order", "doc_type"), pk=pk)
        order_pk = doc.order_id
        if request.user.role_code != "admin" and doc.uploaded_by_id != request.user.pk:
            raise PermissionDenied("Можно удалять только загруженные вами документы.")
        if doc.status == "verified":
            messages.error(
                request,
                "Проверенный таможней документ защищён от удаления. / 已通过报关审核的单证受审计保护，不可删除。",
            )
            return redirect("orders:documents", pk=order_pk)

        code = doc.doc_type.code
        doc.delete()
        messages.info(request, f"Документ {code} удалён. / 单证 {code} 已删除。")
        return redirect("orders:documents", pk=order_pk)
