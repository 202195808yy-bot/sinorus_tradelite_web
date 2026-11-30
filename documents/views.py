import hashlib
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from orders.models import Order
from .forms import DocumentUploadForm
from .models import Document, DocumentType


class DocumentChecklistView(LoginRequiredMixin, View):
    """P-16: Order document package & completeness checklist."""
    template_name = "documents/doc_checklist.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        docs = order.documents.select_related("doc_type", "uploaded_by", "verified_by")
        uploaded_ids = set(docs.values_list("doc_type_id", flat=True))
        checklist = [
            {"type": dt, "present": dt.id in uploaded_ids}
            for dt in DocumentType.objects.filter(is_required=True)
        ]
        return render(request, self.template_name, {"order": order, "docs": docs, "checklist": checklist})


class DocumentUploadView(RoleRequiredMixin, View):
    """P-17: Upload trade document with SHA-256 deduplication."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "documents/doc_upload.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        return render(request, self.template_name, {"order": order, "form": DocumentUploadForm()})

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        verify_id = request.POST.get("verify_doc_id")
        if verify_id and request.user.role_code in ("customs", "admin"):
            doc = get_object_or_404(Document, pk=verify_id, order=order)
            doc.status = "verified"
            doc.verified_by = request.user
            doc.verified_at = timezone.now()
            doc.save()
            messages.success(request, "Документ проверен таможенным представителем.")
            return redirect("orders:documents", pk=order.pk)

        form = DocumentUploadForm(request.POST, request.FILES)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.order = order
            doc.uploaded_by = request.user
            fobj = request.FILES.get("file")
            if fobj:
                raw = fobj.read()
                doc.file_hash = hashlib.sha256(raw).hexdigest()
                doc.size_kb = max(1, len(raw) // 1024)
                fobj.seek(0)
            else:
                doc.file_hash = hashlib.sha256(f"{order.pk}-{timezone.now().timestamp()}".encode()).hexdigest()
                doc.size_kb = 1
            doc.save()
            messages.success(request, "Документ успешно загружен.")
            return redirect("orders:documents", pk=order.pk)
        return render(request, self.template_name, {"order": order, "form": form})
