import hashlib
import html
import mimetypes
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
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
from .rules import (
    allowed_doc_types_for_role,
    can_role_upload_doc_type,
    owner_label_for_doc_type,
    upload_hint_for_role,
)


def _dedupe_active_docs(docs):
    """Keep one active document per (order_id, doc_type_id): verified wins, else latest uploaded_at."""
    winners = {}
    for d in docs:
        key = (d.order_id, d.doc_type_id)
        cur = winners.get(key)
        if cur is None:
            winners[key] = d
        elif cur.status != "verified" and d.status == "verified":
            winners[key] = d
        elif cur.status == d.status and d.uploaded_at and (
            not cur.uploaded_at or d.uploaded_at > cur.uploaded_at
        ):
            winners[key] = d
    keep_ids = {d.pk for d in winners.values()}
    return [d for d in docs if d.pk in keep_ids]


class DocumentListView(RoleRequiredMixin, View):
    """M6 Global Document Center: grouped by order (collapsible) with optional flat list, filter & search."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "documents/doc_list.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        status_filter = request.GET.get("status", "").strip()
        view_mode = request.GET.get("view", "grouped").strip()
        if view_mode not in ("grouped", "flat"):
            view_mode = "grouped"
        today = timezone.localdate()
        expiring_cutoff = today + timedelta(days=30)

        scoped_orders = _scoped_orders(request.user)
        base_docs = list(
            Document.objects.filter(order__in=scoped_orders)
            .only("id", "order_id", "doc_type_id", "status", "uploaded_at")
            .order_by("-uploaded_at")
        )
        active_ids = [d.pk for d in _dedupe_active_docs(base_docs)]
        qs = (
            Document.objects.filter(pk__in=active_ids)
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

        total_docs = qs.count()
        required_types = list(DocumentType.objects.filter(is_required=True).order_by("code"))
        required_count = len(required_types)
        can_upload_docs = request.user.role_code in ("buyer", "supplier", "logistics")

        if view_mode == "flat":
            paginator = Paginator(qs, 15)
            page_obj = paginator.get_page(request.GET.get("page"))
            for d in page_obj:
                d.is_expired = bool(d.expires_at and d.expires_at < today)
                d.is_expiring_soon = bool(d.expires_at and today <= d.expires_at <= expiring_cutoff)
            return render(
                request,
                self.template_name,
                {
                    "view_mode": "flat",
                    "docs": page_obj,
                    "page_obj": page_obj,
                    "total_docs": total_docs,
                    "active_status": status_filter,
                    "q": q,
                    "can_upload_docs": can_upload_docs,
                },
            )

        # Grouped-by-order view (compact 1-row-per-order accordion)
        orders_qs = scoped_orders.exclude(status=Order.Status.CANCELLED).select_related(
            "buyer_company", "supplier_company"
        ).order_by("-created_at")

        if q or status_filter:
            matching_order_ids = set(qs.values_list("order_id", flat=True))
            if q and not status_filter:
                # Also match orders by order number even if they have 0 docs yet
                matching_order_ids |= set(
                    orders_qs.filter(number__icontains=q).values_list("id", flat=True)
                )
            orders_qs = orders_qs.filter(id__in=matching_order_ids)

        order_paginator = Paginator(orders_qs, 10)
        order_page = order_paginator.get_page(request.GET.get("page"))
        page_orders = list(order_page)

        # Fetch filtered docs for display + all non-rejected docs for completeness check
        docs_by_order = {}
        for d in qs.filter(order__in=page_orders):
            d.is_expired = bool(d.expires_at and d.expires_at < today)
            d.is_expiring_soon = bool(d.expires_at and today <= d.expires_at <= expiring_cutoff)
            docs_by_order.setdefault(d.order_id, []).append(d)

        present_by_order = {}
        for oid, dt_id in (
            Document.objects.filter(order__in=page_orders)
            .exclude(status="rejected")
            .values_list("order_id", "doc_type_id")
        ):
            present_by_order.setdefault(oid, set()).add(dt_id)

        order_groups = []
        auto_expanded_any = False
        for o in page_orders:
            o_docs = docs_by_order.get(o.id, [])
            present_ids = present_by_order.get(o.id, set())
            missing_types = [dt for dt in required_types if dt.id not in present_ids]
            my_missing_types = [dt for dt in missing_types if can_role_upload_doc_type(request.user.role_code, dt.code)]
            other_missing_types = [dt for dt in missing_types if not can_role_upload_doc_type(request.user.role_code, dt.code)]
            pending_cnt = sum(1 for d in o_docs if d.status == "uploaded")
            alert_cnt = sum(1 for d in o_docs if d.is_expired or d.is_expiring_soon)
            should_expand = bool(q or status_filter)
            if not should_expand and not auto_expanded_any and (pending_cnt > 0 or missing_types):
                should_expand = True
                auto_expanded_any = True
            order_groups.append(
                {
                    "order": o,
                    "docs": o_docs,
                    "doc_count": len(o_docs),
                    "present_count": required_count - len(missing_types),
                    "required_count": required_count,
                    "missing_types": missing_types,
                    "my_missing_types": my_missing_types,
                    "other_missing_types": other_missing_types,
                    "pending_count": pending_cnt,
                    "alert_count": alert_cnt,
                    "expanded": should_expand,
                }
            )

        return render(
            request,
            self.template_name,
            {
                "view_mode": "grouped",
                "order_groups": order_groups,
                "page_obj": order_page,
                "total_docs": total_docs,
                "total_orders": order_paginator.count,
                "active_status": status_filter,
                "q": q,
                "can_upload_docs": can_upload_docs,
            },
        )


class DocumentChecklistView(RoleRequiredMixin, View):
    """P-16: Order document package, completeness checklist & expiry alerts."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "documents/doc_checklist.html"

    def get(self, request, pk):
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        today = timezone.localdate()
        expiring_cutoff = today + timedelta(days=30)

        docs = _dedupe_active_docs(
            list(order.documents.select_related("doc_type", "shipment", "uploaded_by", "verified_by").order_by("-uploaded_at"))
        )
        for d in docs:
            d.is_expired = bool(d.expires_at and d.expires_at < today)
            d.is_expiring_soon = bool(d.expires_at and today <= d.expires_at <= expiring_cutoff)

        uploaded_ids = {d.doc_type_id for d in docs if d.status != "rejected"}
        verified_ids = {d.doc_type_id for d in docs if d.status == "verified"}
        required_types = list(DocumentType.objects.filter(is_required=True).order_by("code"))
        lang = getattr(request, "LANGUAGE_CODE", "ru")
        role_code = request.user.role_code
        checklist = [
            {
                "type": dt,
                "present": dt.id in uploaded_ids,
                "verified": dt.id in verified_ids,
                "owner_label": owner_label_for_doc_type(dt.code, lang),
                "can_upload": can_role_upload_doc_type(role_code, dt.code),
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
                "can_upload_any": allowed_doc_types_for_role(role_code).exists(),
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
        lang = getattr(request, "LANGUAGE_CODE", "ru")
        return render(
            request,
            self.template_name,
            {
                "order": order,
                "form": DocumentUploadForm(order=order, role_code=request.user.role_code),
                "upload_hint": upload_hint_for_role(request.user.role_code, lang),
            },
        )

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
                    body=f"Заказ {order.number} — {doc.doc_type.name_ru} / 订单 {order.number} — {doc.doc_type.name_cn}",
                )

            if verify_id:
                messages.success(request, f"Документ {doc.doc_type.code} подтверждён таможенным представителем. / 单证审核通过。")
            else:
                messages.warning(request, f"Документ {doc.doc_type.code} отклонён — требуется повторная загрузка. / 单证已驳回。")
            return redirect("orders:documents", pk=order.pk)

        form = DocumentUploadForm(request.POST, request.FILES, order=order, role_code=request.user.role_code)
        if form.is_valid():
            doc = form.save(commit=False)
            if not can_role_upload_doc_type(request.user.role_code, doc.doc_type.code):
                raise PermissionDenied("Ваша роль не уполномочена загружать данный тип документа. / 当前角色无权上传该类型单证。")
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

            same_type_qs = Document.objects.filter(order=order, doc_type=doc.doc_type).order_by("-uploaded_at")
            if same_type_qs.filter(status="verified").exists():
                messages.warning(
                    request,
                    f"Документ «{doc.doc_type.name_ru}» по заказу {order.number} уже проверен и зафиксирован — повторная загрузка не требуется. / "
                    f"订单 {order.number} 的「{doc.doc_type.name_cn or doc.doc_type.name_ru}」已核验通过，无需重复上传。",
                )
                return redirect("orders:documents", pk=order.pk)

            existing = same_type_qs.first()
            replaced = False
            if existing:
                if fobj:
                    existing.file = fobj
                existing.file_url = doc.file_url
                existing.file_hash = doc.file_hash
                existing.size_kb = doc.size_kb
                existing.expires_at = doc.expires_at
                existing.status = "uploaded"
                existing.uploaded_by = request.user
                existing.uploaded_at = timezone.now()
                existing.verified_by = None
                existing.verified_at = None
                existing.save()
                same_type_qs.exclude(pk=existing.pk).delete()
                doc = existing
                replaced = True
            else:
                doc.save()

            for broker in User.objects.filter(role__code="customs", is_active=True).exclude(pk=request.user.pk):
                Notification.objects.create(
                    user=broker,
                    order=order,
                    ntype="doc_uploaded",
                    title=f"Новый документ {doc.doc_type.code} на проверку / 新单证待审核 ({doc.doc_type.code})",
                    body=f"Заказ {order.number} — {doc.doc_type.name_ru} / 订单 {order.number} — {doc.doc_type.name_cn}",
                )
            if replaced:
                messages.success(
                    request,
                    "Предыдущая версия документа заменена новой и отправлена на проверку. / 已覆盖更新该类型单证，并通知报关代理重新审核。",
                )
            else:
                messages.success(request, "Документ успешно загружен (SHA-256 проверен). / 单证上传成功，已通知报关代理审核。")
            return redirect("orders:documents", pk=order.pk)

        lang = getattr(request, "LANGUAGE_CODE", "ru")
        return render(
            request,
            self.template_name,
            {
                "order": order,
                "form": form,
                "upload_hint": upload_hint_for_role(request.user.role_code, lang),
            },
        )


def _render_doc_preview_html(doc):
    """Fallback bilingual HTML preview sheet when binary attachment is absent (e.g. demo seed or pre-GCS record)."""
    status_map = {
        "verified": ("已核验 / Проверен", "#198754", "#d1e7dd"),
        "rejected": ("已驳回 / Отклонён", "#dc3545", "#f8d7da"),
        "uploaded": ("待审核 / На проверке", "#6c757d", "#e2e3e5"),
    }
    st_label, st_fg, st_bg = status_map.get(doc.status, (doc.status, "#495057", "#e9ecef"))
    esc = html.escape
    uploader = doc.uploaded_by.get_full_name() or doc.uploaded_by.username if doc.uploaded_by else "—"
    verifier = doc.verified_by.get_full_name() or doc.verified_by.username if doc.verified_by else "—"
    uploaded_str = timezone.localtime(doc.uploaded_at).strftime("%Y-%m-%d %H:%M") if doc.uploaded_at else "—"
    expires_str = doc.expires_at.isoformat() if doc.expires_at else "—"
    return f"""<!doctype html>
<html lang="zh-Hans">
<head>
<meta charset="utf-8">
<title>{esc(doc.doc_type.code)} · {esc(doc.order.number)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 24px; background: #f8fafc; color: #1e293b; }}
  .sheet {{ max-width: 680px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 24px 28px; box-shadow: 0 2px 10px rgba(15,23,42,.04); }}
  .head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; border-bottom: 1px solid #e2e8f0; padding-bottom: 14px; margin-bottom: 18px; }}
  .title {{ font-size: 18px; font-weight: 700; margin: 0 0 4px; }}
  .sub {{ font-size: 13px; color: #64748b; margin: 0; }}
  .badge {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; color: {st_fg}; background: {st_bg}; white-space: nowrap; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ text-align: left; padding: 9px 6px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }}
  th {{ width: 38%; color: #64748b; font-weight: 500; }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; background: #f1f5f9; padding: 2px 6px; border-radius: 4px; word-break: break-all; }}
  .note {{ margin-top: 18px; padding: 10px 12px; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; font-size: 12px; color: #1e40af; }}
</style>
</head>
<body>
  <div class="sheet">
    <div class="head">
      <div>
        <h1 class="title">{esc(doc.doc_type.code)} — {esc(doc.doc_type.name_cn or doc.doc_type.name_ru)}</h1>
        <p class="sub">{esc(doc.doc_type.name_ru)}</p>
      </div>
      <span class="badge">{esc(st_label)}</span>
    </div>
    <table>
      <tr><th>订单编号 / Заказ</th><td><strong>{esc(doc.order.number)}</strong></td></tr>
      <tr><th>上传人 / Загрузил</th><td>{esc(uploader)}</td></tr>
      <tr><th>上传时间 / Дата загрузки</th><td>{esc(uploaded_str)}</td></tr>
      <tr><th>核验人 / Проверил</th><td>{esc(verifier)}</td></tr>
      <tr><th>有效期 / Срок действия</th><td>{esc(expires_str)}</td></tr>
      <tr><th>文件大小 / Размер</th><td>{esc(str(doc.size_kb))} KB</td></tr>
      <tr><th>SHA-256 校验码</th><td><code>{esc(doc.file_hash or '—')}</code></td></tr>
    </table>
    <div class="note">当前记录为系统归档元数据单证（无原始二进制附件），重新上传新文件后即可直接在线预览原件（PDF / 图片）。<br>Архивная карточка документа (исходный файл не прикреплён). Загрузите новый файл для просмотра оригинала.</div>
  </div>
</body>
</html>"""


class DocumentDownloadView(RoleRequiredMixin, View):
    """Authenticated document download & inline preview endpoint (?inline=1)."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")

    def get(self, request, pk):
        doc = get_object_or_404(
            Document.objects.select_related("order", "doc_type", "uploaded_by", "verified_by").filter(
                order__in=_scoped_orders(request.user)
            ),
            pk=pk,
        )
        inline = request.GET.get("inline") in ("1", "true", "yes")
        if doc.file:
            try:
                filename = doc.file.name.split("/")[-1]
                ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
                return FileResponse(
                    doc.file.open("rb"),
                    as_attachment=not inline,
                    filename=filename,
                    content_type=ctype,
                )
            except (FileNotFoundError, OSError):
                pass
        if doc.file_url and doc.file_url.startswith(("http://", "https://")):
            return redirect(doc.file_url)
        body = _render_doc_preview_html(doc)
        resp = HttpResponse(body, content_type="text/html; charset=utf-8")
        if not inline:
            resp["Content-Disposition"] = f'attachment; filename="{doc.order.number}_{doc.doc_type.code}.html"'
        return resp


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
