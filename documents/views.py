import hashlib
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from orders.models import Order
from .forms import DocumentUploadForm
from .models import Document, DocumentType


class DocumentChecklistView(LoginRequiredMixin, View):
    """P-16: Order document package, completeness checklist & expiry alerts."""
    template_name = "documents/doc_checklist.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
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
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "documents/doc_upload.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        return render(request, self.template_name, {"order": order, "form": DocumentUploadForm(order=order)})

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)

        verify_id = request.POST.get("verify_doc_id")
        reject_id = request.POST.get("reject_doc_id")
        if verify_id or reject_id:
            if request.user.role_code not in ("customs", "admin"):
                raise PermissionDenied("Только таможенный представитель или администратор может проверять документы.")
            target_id = verify_id or reject_id
            doc = get_object_or_404(Document, pk=target_id, order=order)
            doc.status = "verified" if verify_id else "rejected"
            doc.verified_by = request.user
            doc.verified_at = timezone.now()
            doc.save(update_fields=["status", "verified_by", "verified_at"])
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
            messages.success(request, "Документ успешно загружен (SHA-256 проверен). / 单证上传成功。")
            return redirect("orders:documents", pk=order.pk)

        return render(request, self.template_name, {"order": order, "form": form})
