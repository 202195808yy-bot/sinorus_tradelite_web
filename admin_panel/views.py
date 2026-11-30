from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from accounts.models import Role, User
from core.permissions import RoleRequiredMixin
from documents.models import DocumentType
from .models import AuditLog, SyncLog


class UsersAdminView(RoleRequiredMixin, View):
    """P-23: User & RBAC role administration (Admin R6 only)."""
    allowed_roles = ("admin",)
    template_name = "admin_panel/users.html"

    def get(self, request):
        users = User.objects.select_related("role", "company").order_by("id")
        return render(request, self.template_name, {"users": users, "roles": Role.objects.all()})

    def post(self, request):
        target = get_object_or_404(User, pk=request.POST.get("user_id"))
        new_role_id = request.POST.get("role_id")
        if new_role_id:
            new_role = get_object_or_404(Role, pk=new_role_id)
            if target.role_code == "admin" and new_role.code != "admin":
                admins_left = User.objects.filter(role__code="admin", is_active=True).exclude(pk=target.pk).count()
                if admins_left == 0:
                    messages.error(request, "Нельзя снять права у последнего администратора.")
                    return redirect("admin_panel:users")
            target.role = new_role
            target.save(update_fields=["role"])
            AuditLog.objects.create(
                actor=request.user,
                action="change_role",
                target_model="User",
                target_id=target.pk,
                details={"new_role": new_role.code},
            )
            messages.success(request, f"Роль пользователя {target.username} обновлена.")
        return redirect("admin_panel:users")


class DictionariesAuditView(RoleRequiredMixin, View):
    """P-24: System dictionaries and audit/sync logs (Admin R6 only)."""
    allowed_roles = ("admin",)
    template_name = "admin_panel/dictionaries.html"

    def get(self, request):
        return render(
            request,
            self.template_name,
            {
                "doc_types": DocumentType.objects.all(),
                "audit_logs": AuditLog.objects.select_related("actor").order_by("-created_at")[:30],
                "sync_logs": SyncLog.objects.select_related("user").order_by("-server_ts")[:30],
            },
        )
