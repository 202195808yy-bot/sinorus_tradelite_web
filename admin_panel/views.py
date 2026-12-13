import csv
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from accounts.models import Role, User
from catalog.models import Category
from core.permissions import RoleRequiredMixin
from documents.models import DocumentType
from .models import AuditLog, SyncLog


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or None


class UsersAdminView(RoleRequiredMixin, View):
    """P-23: User & RBAC role administration with audit logging (Admin R6 only)."""
    allowed_roles = ("admin",)
    template_name = "admin_panel/users.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        role_filter = request.GET.get("role", "").strip()
        qs = User.objects.select_related("role", "company").order_by("id")
        if role_filter:
            qs = qs.filter(role__code=role_filter)
        if q:
            qs = qs.filter(
                Q(username__icontains=q)
                | Q(full_name__icontains=q)
                | Q(email__icontains=q)
                | Q(company__name_ru__icontains=q)
            )
        return render(
            request,
            self.template_name,
            {
                "users": qs,
                "roles": Role.objects.all().order_by("id"),
                "q": q,
                "active_role": role_filter,
            },
        )

    @transaction.atomic
    def post(self, request):
        target = get_object_or_404(User, pk=request.POST.get("user_id"))
        action = request.POST.get("action", "change_role")

        if action == "verify_company":
            if target.company and not target.company.verified_at:
                target.company.verified_at = timezone.now()
                target.company.save(update_fields=["verified_at", "updated_at"])
                AuditLog.objects.create(
                    actor=request.user,
                    action="verify_company",
                    target_model="Company",
                    target_id=target.company_id,
                    details={"company_ru": target.company.name_ru, "inn": target.company.inn or ""},
                    ip_address=_client_ip(request),
                )
                messages.success(request, f"Компания «{target.company.name_ru}» подтверждена. / 企业资质已认证通过。")
            return redirect("admin_panel:users")

        if action == "toggle_active":
            if target.pk == request.user.pk:
                messages.error(request, "Нельзя деактивировать собственный аккаунт. / 不能停用当前登录账号。")
                return redirect("admin_panel:users")
            if target.is_active and target.role_code == "admin":
                admins_left = User.objects.filter(role__code="admin", is_active=True).exclude(pk=target.pk).count()
                if admins_left == 0:
                    messages.error(request, "Нельзя заблокировать последнего активного администратора. / 不能停用最后一位管理员。")
                    return redirect("admin_panel:users")
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            AuditLog.objects.create(
                actor=request.user,
                action="toggle_active",
                target_model="User",
                target_id=target.pk,
                details={"username": target.username, "is_active": target.is_active},
                ip_address=_client_ip(request),
            )
            state_label = "активирован / 已启用" if target.is_active else "заблокирован / 已停用"
            messages.success(request, f"Пользователь {target.username} {state_label}.")
            return redirect("admin_panel:users")

        new_role_id = request.POST.get("role_id")
        if new_role_id:
            new_role = get_object_or_404(Role, pk=new_role_id)
            old_role_code = target.role_code
            if old_role_code == "admin" and new_role.code != "admin":
                admins_left = User.objects.filter(role__code="admin", is_active=True).exclude(pk=target.pk).count()
                if admins_left == 0:
                    messages.error(request, "Нельзя снять права у последнего администратора. / 不能降级最后一位管理员。")
                    return redirect("admin_panel:users")
            target.role = new_role
            target.save(update_fields=["role"])
            AuditLog.objects.create(
                actor=request.user,
                action="change_role",
                target_model="User",
                target_id=target.pk,
                details={"username": target.username, "old_role": old_role_code, "new_role": new_role.code},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Роль пользователя {target.username} обновлена на {new_role.code}. / 角色已更新。")
        return redirect("admin_panel:users")


class DictionariesAuditView(RoleRequiredMixin, View):
    """P-24: System dictionaries (DocumentType/Category) and AuditLog/SyncLog (Admin R6 only)."""
    allowed_roles = ("admin",)
    template_name = "admin_panel/dictionaries.html"

    def get(self, request):
        action_filter = request.GET.get("action", "").strip()
        audit_qs = AuditLog.objects.select_related("actor").order_by("-created_at")
        if action_filter:
            audit_qs = audit_qs.filter(action=action_filter)

        if request.GET.get("export") == "audit_csv":
            resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
            resp["Content-Disposition"] = 'attachment; filename="sinorus_audit_log.csv"'
            writer = csv.writer(resp)
            writer.writerow(["Timestamp", "Actor", "Action", "Target Model", "Target ID", "IP", "Details"])
            for row in audit_qs[:500]:
                writer.writerow([
                    row.created_at.isoformat(),
                    row.actor.username if row.actor else "",
                    row.action,
                    row.target_model,
                    row.target_id or "",
                    row.ip_address or "",
                    row.details,
                ])
            return resp
        return render(
            request,
            self.template_name,
            {
                "doc_types": DocumentType.objects.all().order_by("code"),
                "categories": Category.objects.all().order_by("code"),
                "audit_logs": audit_qs[:50],
                "sync_logs": SyncLog.objects.select_related("user", "device").order_by("-server_ts")[:30],
                "action_filter": action_filter,
            },
        )

    @transaction.atomic
    def post(self, request):
        action = request.POST.get("action")
        if action == "add_doc_type":
            code = (request.POST.get("code") or "").strip().upper()
            name_ru = (request.POST.get("name_ru") or "").strip()
            name_cn = (request.POST.get("name_cn") or "").strip()
            is_required = request.POST.get("is_required") == "on"
            if not code or not name_ru or not name_cn:
                messages.error(request, "Заполните код и двуязычные названия типа документа. / 请填写完整的单证类型信息。")
                return redirect("admin_panel:dictionaries")
            if DocumentType.objects.filter(code=code).exists():
                messages.warning(request, f"Тип документа {code} уже существует. / 单证类型 {code} 已存在。")
                return redirect("admin_panel:dictionaries")
            dt = DocumentType.objects.create(code=code, name_ru=name_ru, name_cn=name_cn, is_required=is_required)
            AuditLog.objects.create(
                actor=request.user,
                action="create_doc_type",
                target_model="DocumentType",
                target_id=dt.pk,
                details={"code": dt.code, "is_required": dt.is_required},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Тип документа {dt.code} добавлен. / 单证类型 {dt.code} 已添加。")
        elif action == "add_category":
            code = (request.POST.get("code") or "").strip().upper()
            name_ru = (request.POST.get("name_ru") or "").strip()
            name_cn = (request.POST.get("name_cn") or "").strip()
            if not code or not name_ru or not name_cn:
                messages.error(request, "Заполните код и названия категории. / 请填写完整的分类信息。")
                return redirect("admin_panel:dictionaries")
            if Category.objects.filter(code=code).exists():
                messages.warning(request, f"Категория {code} уже существует. / 分类 {code} 已存在。")
                return redirect("admin_panel:dictionaries")
            cat = Category.objects.create(code=code, name_ru=name_ru, name_cn=name_cn)
            AuditLog.objects.create(
                actor=request.user,
                action="create_category",
                target_model="Category",
                target_id=cat.pk,
                details={"code": cat.code},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Категория {cat.code} добавлена. / 商品分类 {cat.code} 已添加。")
        return redirect("admin_panel:dictionaries")
