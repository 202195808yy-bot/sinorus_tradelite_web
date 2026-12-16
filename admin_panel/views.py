import csv
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.views import View

from accounts.models import Company, Role, User
from catalog.models import Category, Product
from comms.models import Notification
from core.permissions import RoleRequiredMixin
from documents.models import Document, DocumentType
from .models import AuditLog, SyncLog


ACTION_LABELS = {
    "create_category": "Создание категории / 新增商品分类",
    "edit_category": "Правка категории / 编辑商品分类",
    "delete_category": "Удаление категории / 删除商品分类",
    "create_doc_type": "Создание типа документа / 新增单证类型",
    "edit_doc_type": "Правка типа документа / 编辑单证类型",
    "delete_doc_type": "Удаление типа документа / 删除单证类型",
    "change_role": "Смена роли / 变更角色",
    "create_admin": "Новый администратор / 新增运营管理员",
    "reset_password": "Сброс пароля / 重置密码",
    "toggle_active": "Блокировка/активация / 启用停用账号",
    "verify_company": "Верификация компании / 认证企业资质",
    "company_registered": "Регистрация компании / 新企业注册",
    "toggle_consent": "Согласие 152-ФЗ / 个人数据授权变更",
    "edit_company": "Правка компании / 编辑企业信息",
    "order_created": "Создание заказа / 创建订单",
}

MODEL_LABELS = {
    "Category": "Категория / 商品分类",
    "DocumentType": "Тип документа / 单证类型",
    "User": "Пользователь / 用户",
    "Company": "Компания / 企业",
    "Order": "Заказ / 订单",
    "Shipment": "Отгрузка / 运单",
    "Document": "Документ / 单证",
    "Payment": "Платёж / 账单",
}

SYNC_STATUS_LABELS = {
    "applied": "Применено / 已同步",
    "pending": "Ожидает / 待同步",
    "conflict": "Конфликт / 同步冲突",
    "failed": "Ошибка / 同步失败",
}

SYNC_OP_LABELS = {
    "upsert": "Обновление / 新增或更新",
    "INSERT": "Добавление / 新增",
    "UPDATE": "Обновление / 更新",
    "DELETE": "Удаление / 删除",
}

DETAIL_KEY_LABELS = {
    "code": ("Код", "编码"),
    "name_ru": ("Название RU", "俄文名"),
    "name_cn": ("Название CN", "中文名"),
    "username": ("Логин", "账号"),
    "is_active": ("Активен", "状态"),
    "old_role": ("Была роль", "原角色"),
    "new_role": ("Новая роль", "新角色"),
    "is_required": ("Обязательный", "必填"),
    "company_ru": ("Компания", "企业"),
    "inn": ("ИНН", "税号"),
    "order_number": ("Заказ", "订单号"),
    "amount": ("Сумма", "金额"),
    "currency": ("Валюта", "币种"),
}


CONSENT_CODE_LABELS = {
    "pdn_processing_152fz": ("Обработка ПДн (152-ФЗ)", "个人信息处理授权"),
    "crossborder_deal_exchange": ("Трансграничный обмен", "跨境数据共享授权"),
}


def _pick_lang_pair(label: str, is_zh: bool) -> str:
    if " / " in label:
        ru, cn = label.split(" / ", 1)
        return cn.strip() if is_zh else ru.strip()
    return label


def _format_audit_details(details, action: str = "", is_zh: bool = False) -> str:
    if not isinstance(details, dict) or not details:
        return "—"
    parts = []
    for k, v in details.items():
        if v == "" or v is None:
            continue
        k_ru, k_cn = DETAIL_KEY_LABELS.get(k, (k, k))
        if action == "toggle_consent" and k == "code":
            k_ru, k_cn = ("Согласие", "授权项")
        if isinstance(v, bool):
            if action == "toggle_consent" and k == "is_active":
                v_str = ("已恢复" if v else "已撤回") if is_zh else ("Восстановлено" if v else "Отозвано")
            elif k == "is_active":
                v_str = ("已启用" if v else "已停用") if is_zh else ("Активен" if v else "Заблокирован")
            else:
                v_str = ("是" if v else "否") if is_zh else ("Да" if v else "Нет")
        elif isinstance(v, str) and v in CONSENT_CODE_LABELS:
            v_str = CONSENT_CODE_LABELS[v][1 if is_zh else 0]
        else:
            v_str = str(v)
        parts.append(f"{k_cn}：{v_str}" if is_zh else f"{k_ru}: {v_str}")
    return ("，".join(parts) if is_zh else ", ".join(parts)) or "—"


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or None


def _admin_jurisdiction(actor: User) -> str:
    """Return CN for Chinese admins (zh-CN) and RU for Russian admins (ru-RU)."""
    return Company.Country.CN if actor.locale == User.Locale.ZH else Company.Country.RU


def _user_jurisdiction(target: User) -> str:
    """Admins follow their locale (CN/RU); enterprise employees follow their company's country."""
    if target.is_superuser or target.role_code == Role.Code.ADMIN:
        return Company.Country.CN if target.locale == User.Locale.ZH else Company.Country.RU
    if target.company and target.company.country:
        return target.company.country
    return Company.Country.CN if target.locale == User.Locale.ZH else Company.Country.RU


def _can_manage_user(actor: User, target: User) -> bool:
    """Bilateral CN/RU governance (152-FZ + PIPL): admins only manage accounts in their own jurisdiction."""
    if target.pk == actor.pk or target.is_superuser:
        return False
    if _admin_jurisdiction(actor) != _user_jurisdiction(target):
        return False
    if target.role_code == Role.Code.ADMIN and not actor.is_superuser:
        return False
    return True


def _can_manage_company(actor: User, company: Company) -> bool:
    """Bilateral CN/RU governance: admins only verify/reject companies registered in their own country."""
    if not company or company.inn == "0000000001":
        return False
    return company.country == _admin_jurisdiction(actor)


def _can_reset_password(actor: User, target: User) -> bool:
    return _can_manage_user(actor, target)


def _jurisdiction_users_qs(actor_country: str):
    """Strict row-level PII isolation (152-FZ + PIPL): only return users belonging to actor's jurisdiction."""
    is_admin_q = Q(is_superuser=True) | Q(role__code=Role.Code.ADMIN)
    if actor_country == Company.Country.CN:
        admin_match = is_admin_q & Q(locale=User.Locale.ZH)
        non_admin_match = ~is_admin_q & (
            Q(company__country=Company.Country.CN)
            | (Q(company__isnull=True) & Q(locale=User.Locale.ZH))
        )
    else:
        admin_match = is_admin_q & ~Q(locale=User.Locale.ZH)
        non_admin_match = ~is_admin_q & (
            Q(company__country=Company.Country.RU)
            | (Q(company__isnull=True) & ~Q(locale=User.Locale.ZH))
        )
    return (
        User.objects.select_related("role", "company")
        .filter(admin_match | non_admin_match)
        .order_by("id")
    )


class UsersAdminView(RoleRequiredMixin, View):
    """P-23: User & RBAC role administration with audit logging (Admin R6 only)."""
    allowed_roles = ("admin",)
    template_name = "admin_panel/users.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        role_filter = request.GET.get("role", "").strip()
        cq = request.GET.get("cq", "").strip()
        cstatus = request.GET.get("cstatus", "").strip()
        active_tab = request.GET.get("tab", "users")
        if active_tab not in ("users", "companies"):
            active_tab = "users"

        actor_country = _admin_jurisdiction(request.user)
        users_qs = _jurisdiction_users_qs(actor_country)
        users_total = users_qs.count()
        if role_filter:
            users_qs = users_qs.filter(role__code=role_filter)
        if q:
            users_qs = users_qs.filter(
                Q(username__icontains=q)
                | Q(full_name__icontains=q)
                | Q(email__icontains=q)
                | Q(company__name_ru__icontains=q)
                | Q(company__name_cn__icontains=q)
            )
        users_page = Paginator(users_qs, 10).get_page(request.GET.get("u_page"))
        for u in users_page:
            u.can_manage = _can_manage_user(request.user, u)
            u.can_reset_pwd = u.can_manage
            u.jurisdiction = _user_jurisdiction(u)

        companies_base = (
            Company.objects.filter(country=actor_country)
            .annotate(emp_count=Count("employees"))
            .order_by("verified_at", "id")
        )
        companies_total = companies_base.count()
        pending_count = Company.objects.filter(
            verified_at__isnull=True, rejected_at__isnull=True, country=actor_country
        ).count()
        companies_qs = companies_base
        if cstatus == "pending":
            companies_qs = companies_qs.filter(verified_at__isnull=True, rejected_at__isnull=True)
        elif cstatus == "rejected":
            companies_qs = companies_qs.filter(verified_at__isnull=True, rejected_at__isnull=False)
        elif cstatus == "verified":
            companies_qs = companies_qs.filter(verified_at__isnull=False)
        if cq:
            companies_qs = companies_qs.filter(
                Q(name_ru__icontains=cq)
                | Q(name_cn__icontains=cq)
                | Q(inn__icontains=cq)
                | Q(address__icontains=cq)
            )
        companies_page = Paginator(companies_qs, 10).get_page(request.GET.get("c_page"))
        for c in companies_page:
            c.can_manage = _can_manage_company(request.user, c)

        return render(
            request,
            self.template_name,
            {
                "users": users_page,
                "users_page": users_page,
                "users_total": users_total,
                "roles": Role.objects.all().order_by("id"),
                "companies": companies_page,
                "companies_page": companies_page,
                "companies_total": companies_total,
                "pending_count": pending_count,
                "country_choices": Company.Country.choices,
                "q": q,
                "active_role": role_filter,
                "cq": cq,
                "cstatus": cstatus,
                "active_tab": active_tab,
                "actor_country": actor_country,
            },
        )

    @transaction.atomic
    def post(self, request):
        action = request.POST.get("action", "change_role")

        if action == "create_admin":
            if not request.user.is_superuser:
                messages.error(request, "Только суперадминистратор может добавлять новых операторов. / 仅内置超级管理员可新增运营管理员。")
                return redirect("admin_panel:users")
            username = (request.POST.get("username") or "").strip()
            full_name = (request.POST.get("full_name") or "").strip()
            email = (request.POST.get("email") or "").strip().lower()
            password = request.POST.get("password") or ""
            # Enforce bilateral governance: a superadmin can only create ops admins in their own jurisdiction
            locale = User.Locale.ZH if _admin_jurisdiction(request.user) == Company.Country.CN else User.Locale.RU
            if not username or not full_name or not email or len(password) < 8:
                messages.error(request, "Заполните все поля (пароль от 8 символов). / 请完整填写信息（密码至少 8 位）。")
                return redirect("admin_panel:users")
            if User.objects.filter(username__iexact=username).exists():
                messages.error(request, f"Логин {username} уже занят. / 用户名 {username} 已存在。")
                return redirect("admin_panel:users")
            if User.objects.filter(email__iexact=email).exists():
                messages.error(request, f"Email {email} уже зарегистрирован. / 邮箱 {email} 已被使用。")
                return redirect("admin_panel:users")
            ops_company, _ = Company.objects.get_or_create(
                inn="0000000001",
                defaults={
                    "name_ru": "Оператор платформы SinoRus TradeLite",
                    "name_cn": "SinoRus TradeLite 平台运营中心",
                    "country": Company.Country.RU,
                    "address": "г. Владимир, ул. Горького, д. 87 (ВлГУ)",
                    "verified_at": timezone.now(),
                },
            )
            admin_role, _ = Role.objects.get_or_create(
                code=Role.Code.ADMIN,
                defaults={"name_ru": "Администратор платформы", "name_cn": "平台管理员"},
            )
            new_admin = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                full_name=full_name,
                role=admin_role,
                company=ops_company,
                locale=locale,
                is_staff=True,
                is_superuser=False,
            )
            AuditLog.objects.create(
                actor=request.user,
                action="create_admin",
                target_model="User",
                target_id=new_admin.pk,
                details={"username": new_admin.username, "new_role": "admin"},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Оператор {new_admin.username} добавлен. / 运营管理员 {new_admin.username} 已创建。")
            return redirect("admin_panel:users")

        if action == "edit_company":
            messages.warning(
                request,
                "Администратор не редактирует юридические реквизиты компании. Используйте «Отклонить», чтобы компания внесла исправления самостоятельно. / "
                "为符合合规要求，管理员不可直接篡改企业法定资料；如信息有误请点击「驳回」，由企业自行修改并重新提交审核。",
            )
            return redirect(f"{reverse('admin_panel:users')}?tab=companies")

        if action == "reject_company":
            comp = get_object_or_404(Company, pk=request.POST.get("company_id"))
            if not _can_manage_company(request.user, comp):
                messages.error(
                    request,
                    "Нарушение юрисдикции: администратор может отклонять только компании своей страны (РФ/КНР). / "
                    "属地权限限制：您仅可审核或驳回本辖区（中方/俄方）注册的企业。",
                )
                return redirect(f"{reverse('admin_panel:users')}?tab=companies")
            reason = (request.POST.get("rejection_reason") or "").strip()
            if not reason:
                messages.error(request, "Укажите причину отклонения. / 请填写驳回原因，以便企业核对修改。")
                return redirect(f"{reverse('admin_panel:users')}?tab=companies")
            comp.verified_at = None
            comp.rejected_at = timezone.now()
            comp.rejection_reason = reason
            comp.save(update_fields=["verified_at", "rejected_at", "rejection_reason", "updated_at"])
            for emp in comp.employees.filter(is_active=True):
                Notification.objects.create(
                    user=emp,
                    ntype="company_rejected",
                    title=f"Заявка компании «{comp.name_ru}» отклонена / 企业「{comp.name_cn or comp.name_ru}」资质审核已驳回",
                    body=f"Причина: {reason} / 驳回原因：{reason}（请前往「企业与账号」修改资料并重新提交审核）",
                )
            AuditLog.objects.create(
                actor=request.user,
                action="reject_company",
                target_model="Company",
                target_id=comp.pk,
                details={"company_ru": comp.name_ru, "inn": comp.inn or "", "reason": reason},
                ip_address=_client_ip(request),
            )
            messages.info(request, f"Заявка компании «{comp.name_ru}» отклонена, уведомление отправлено. / 已驳回企业申请并通知对方修改重提。")
            return redirect(f"{reverse('admin_panel:users')}?tab=companies")

        if action == "verify_company_direct":
            comp = get_object_or_404(Company, pk=request.POST.get("company_id"))
            if comp.verified_at and comp.inn == "0000000001":
                messages.warning(request, "Оператор платформы имеет встроенную верификацию. / 平台运营主体为系统内置认证，不可取消。")
                return redirect(f"{reverse('admin_panel:users')}?tab=companies")
            if not _can_manage_company(request.user, comp):
                messages.error(
                    request,
                    "Нарушение юрисдикции: администратор может верифицировать только компании своей страны (РФ/КНР). / "
                    "属地权限限制：您仅可审核或管理本辖区（中方/俄方）注册的企业。",
                )
                return redirect(f"{reverse('admin_panel:users')}?tab=companies")
            if comp.verified_at:
                comp.verified_at = None
                msg = f"Верификация компании «{comp.name_ru}» снята. / 已取消企业认证。"
            else:
                comp.verified_at = timezone.now()
                comp.rejected_at = None
                comp.rejection_reason = ""
                msg = f"Компания «{comp.name_ru}» подтверждена. / 企业资质已认证通过。"
                for emp in comp.employees.filter(is_active=True):
                    Notification.objects.create(
                        user=emp,
                        ntype="company_verified",
                        title=f"Компания «{comp.name_ru}» верифицирована / 企业「{comp.name_cn or comp.name_ru}」资质已认证通过",
                        body="Администратор платформы подтвердил реквизиты вашей компании. / 平台管理员已通过您的企业资质审核。",
                    )
            comp.save(update_fields=["verified_at", "rejected_at", "rejection_reason", "updated_at"])
            AuditLog.objects.create(
                actor=request.user,
                action="verify_company",
                target_model="Company",
                target_id=comp.pk,
                details={"company_ru": comp.name_ru, "inn": comp.inn or ""},
                ip_address=_client_ip(request),
            )
            messages.success(request, msg)
            return redirect(f"{reverse('admin_panel:users')}?tab=companies")

        target = get_object_or_404(User, pk=request.POST.get("user_id"))

        if action == "verify_company":
            if target.company and not target.company.verified_at:
                target.company.verified_at = timezone.now()
                target.company.save(update_fields=["verified_at", "updated_at"])
                for emp in target.company.employees.filter(is_active=True):
                    Notification.objects.create(
                        user=emp,
                        ntype="company_verified",
                        title=f"Компания «{target.company.name_ru}» верифицирована / 企业「{target.company.name_cn or target.company.name_ru}」资质已认证通过",
                        body="Администратор платформы подтвердил реквизиты вашей компании. / 平台管理员已通过您的企业资质审核。",
                    )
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

        if action == "reset_password":
            new_pwd = request.POST.get("new_password") or ""
            if target.is_superuser:
                messages.error(request, "Пароль суперадминистратора нельзя сбросить через веб-панель. / 内置超级管理员密码禁止在后台重置。")
                return redirect("admin_panel:users")
            if target.role_code == "admin" and not request.user.is_superuser:
                messages.error(request, "Только суперадминистратор может сбрасывать пароль оператора. / 仅内置超管可重置运营管理员密码。")
                return redirect("admin_panel:users")
            if not _can_reset_password(request.user, target):
                messages.error(
                    request,
                    "Региональный оператор может сбрасывать пароли только пользователей своей страны (РФ/КНР). / 区域运营管理员仅可重置本国（中方/俄方）企业员工密码。",
                )
                return redirect("admin_panel:users")
            if len(new_pwd) < 8:
                messages.error(request, "Новый пароль должен содержать не менее 8 символов. / 临时密码至少需要 8 位字符。")
                return redirect("admin_panel:users")
            target.set_password(new_pwd)
            target.save(update_fields=["password"])
            AuditLog.objects.create(
                actor=request.user,
                action="reset_password",
                target_model="User",
                target_id=target.pk,
                details={"username": target.username},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Пароль пользователя {target.username} сброшен. / 已为 {target.username} 重置临时密码。")
            return redirect("admin_panel:users")

        if action == "toggle_active":
            if target.pk == request.user.pk:
                messages.error(request, "Нельзя деактивировать собственный аккаунт. / 不能停用当前登录账号。")
                return redirect("admin_panel:users")
            if target.is_active and target.is_superuser:
                messages.error(request, "Нельзя заблокировать встроенного суперадминистратора. / 不能停用内置超级管理员账号。")
                return redirect("admin_panel:users")
            if not _can_manage_user(request.user, target):
                messages.error(
                    request,
                    "Нарушение юрисдикции (152-ФЗ / PIPL): вы можете управлять только пользователями своей страны (РФ/КНР). / "
                    "属地合规限制（152-ФЗ / PIPL）：您仅可启停本辖区（中方/俄方）内的用户账号。",
                )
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
            if not _can_manage_user(request.user, target):
                messages.error(
                    request,
                    "Нарушение юрисдикции (152-ФЗ / PIPL): вы можете менять роли только пользователям своей страны (РФ/КНР). / "
                    "属地合规限制（152-ФЗ / PIPL）：您仅可变更本辖区（中方/俄方）内的用户角色。",
                )
                return redirect("admin_panel:users")
            new_role = get_object_or_404(Role, pk=new_role_id)
            old_role_code = target.role_code
            if new_role.code == "admin" and Company.objects.filter(inn="0000000001").exists():
                if not target.company or target.company.inn != "0000000001":
                    messages.error(
                        request,
                        "Роль администратора доступна только сотрудникам оператора платформы. / 仅限「平台运营中心」内部账号担任平台管理员。",
                    )
                    return redirect("admin_panel:users")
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
        date_from = request.GET.get("date_from", "").strip()
        date_to = request.GET.get("date_to", "").strip()
        dict_q = request.GET.get("q", "").strip()
        active_tab = request.GET.get("tab", "").strip()
        if active_tab not in ("doc_types", "categories", "audit", "sync"):
            if action_filter or date_from or date_to or request.GET.get("audit_page"):
                active_tab = "audit"
            elif request.GET.get("sync_page"):
                active_tab = "sync"
            elif request.GET.get("cat_page"):
                active_tab = "categories"
            else:
                active_tab = "doc_types"
        audit_qs = AuditLog.objects.select_related("actor").order_by("-created_at")
        if action_filter:
            q_lower = action_filter.lower()
            matched_actions = [
                code for code, label in ACTION_LABELS.items()
                if q_lower in code.lower() or q_lower in label.lower()
            ]
            cond = Q(action__icontains=action_filter) | Q(actor__username__icontains=action_filter) | Q(target_model__icontains=action_filter)
            if matched_actions:
                cond |= Q(action__in=matched_actions)
            audit_qs = audit_qs.filter(cond)
        if date_from:
            audit_qs = audit_qs.filter(created_at__date__gte=date_from)
        if date_to:
            audit_qs = audit_qs.filter(created_at__date__lte=date_to)

        if request.GET.get("export") == "audit_csv":
            resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
            resp["Content-Disposition"] = 'attachment; filename="sinorus_audit_log.csv"'
            writer = csv.writer(resp)
            writer.writerow(["Timestamp", "Actor", "Action", "Target Model", "Target ID", "IP", "Details"])
            for row in audit_qs[:5000]:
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
        cookie_lang = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        current_lang = cookie_lang if cookie_lang in ("ru", "zh-hans", "en") else (translation.get_language() or "ru")
        is_zh = current_lang == "zh-hans"

        company_names_cn = {
            c.pk: (c.name_cn or c.name_ru) for c in Company.objects.only("id", "name_cn", "name_ru")
        }

        audit_paginator = Paginator(audit_qs, 15)
        audit_page = audit_paginator.get_page(request.GET.get("audit_page"))
        for a in audit_page:
            a.action_display = _pick_lang_pair(ACTION_LABELS.get(a.action, a.action), is_zh)
            m_label = _pick_lang_pair(MODEL_LABELS.get(a.target_model, a.target_model), is_zh)
            det = a.details if isinstance(a.details, dict) else {}
            if a.target_model == "User":
                biz_ref = det.get("username")
            elif a.target_model == "Company":
                biz_ref = (company_names_cn.get(a.target_id) if is_zh else None) or det.get("company_ru")
            elif a.target_model == "Order":
                biz_ref = det.get("order_number")
            else:
                biz_ref = det.get("code") or det.get("username") or det.get("order_number") or det.get("company_ru")

            if biz_ref:
                a.target_display = f"{m_label}（{biz_ref}）" if is_zh else f"{m_label} ({biz_ref})"
            elif a.target_id:
                a.target_display = f"{m_label}（编号 {a.target_id}）" if is_zh else f"{m_label} №{a.target_id}"
            else:
                a.target_display = m_label
            a.details_display = _format_audit_details(a.details, action=a.action, is_zh=is_zh)

        sync_qs = SyncLog.objects.select_related("user", "device").order_by("-server_ts")
        sync_paginator = Paginator(sync_qs, 10)
        sync_page = sync_paginator.get_page(request.GET.get("sync_page"))
        for s in sync_page:
            e_label = _pick_lang_pair(MODEL_LABELS.get(s.entity, s.entity), is_zh)
            op_label = _pick_lang_pair(SYNC_OP_LABELS.get(s.operation, s.operation), is_zh)
            s.entity_display = f"{e_label}（{op_label}）" if is_zh else f"{e_label} ({op_label})"
            s.status_display = _pick_lang_pair(SYNC_STATUS_LABELS.get(s.status, s.status), is_zh)

        doc_types_qs = DocumentType.objects.all().order_by("code")
        categories_qs = Category.objects.all().order_by("code")
        doc_types_total = doc_types_qs.count()
        categories_total = categories_qs.count()
        if dict_q and active_tab == "doc_types":
            doc_types_qs = doc_types_qs.filter(
                Q(code__icontains=dict_q) | Q(name_ru__icontains=dict_q) | Q(name_cn__icontains=dict_q)
            )
        if dict_q and active_tab == "categories":
            categories_qs = categories_qs.filter(
                Q(code__icontains=dict_q) | Q(name_ru__icontains=dict_q) | Q(name_cn__icontains=dict_q)
            )
        doc_types_page = Paginator(doc_types_qs, 10).get_page(request.GET.get("doc_page"))
        categories_page = Paginator(categories_qs, 10).get_page(request.GET.get("cat_page"))

        return render(
            request,
            self.template_name,
            {
                "doc_types": doc_types_page,
                "doc_types_page": doc_types_page,
                "doc_types_total": doc_types_total,
                "categories": categories_page,
                "categories_page": categories_page,
                "categories_total": categories_total,
                "dict_q": dict_q,
                "audit_logs": audit_page,
                "audit_page": audit_page,
                "audit_total": audit_paginator.count,
                "sync_logs": sync_page,
                "sync_page": sync_page,
                "sync_total": sync_paginator.count,
                "action_filter": action_filter,
                "date_from": date_from,
                "date_to": date_to,
                "active_tab": active_tab,
                "action_choices": [
                    (code, label.split(" / ", 1)[0], label.split(" / ", 1)[1] if " / " in label else label)
                    for code, label in ACTION_LABELS.items()
                ],
            },
        )

    @transaction.atomic
    def post(self, request):
        action = request.POST.get("action")
        cat_actions = ("add_category", "edit_category", "delete_category")
        target_tab = "categories" if action in cat_actions else "doc_types"
        back_url = f"{reverse('admin_panel:dictionaries')}?tab={target_tab}"
        if action == "add_doc_type":
            code = (request.POST.get("code") or "").strip().upper()
            name_ru = (request.POST.get("name_ru") or "").strip()
            name_cn = (request.POST.get("name_cn") or "").strip()
            is_required = request.POST.get("is_required") == "on"
            if not code or not name_ru or not name_cn:
                messages.error(request, "Заполните код и двуязычные названия типа документа. / 请填写完整的单证类型信息。")
                return redirect(back_url)
            if DocumentType.objects.filter(code=code).exists():
                messages.warning(request, f"Тип документа {code} уже существует. / 单证类型 {code} 已存在。")
                return redirect(back_url)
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
                return redirect(back_url)
            if Category.objects.filter(code=code).exists():
                messages.warning(request, f"Категория {code} уже существует. / 分类 {code} 已存在。")
                return redirect(back_url)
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
        elif action == "edit_category":
            cat = get_object_or_404(Category, pk=request.POST.get("category_id"))
            name_ru = (request.POST.get("name_ru") or "").strip()
            name_cn = (request.POST.get("name_cn") or "").strip()
            if not name_ru or not name_cn:
                messages.error(request, "Укажите названия категории (RU и CN). / 请填写完整的中俄分类名称。")
                return redirect(back_url)
            cat.name_ru = name_ru
            cat.name_cn = name_cn
            cat.save(update_fields=["name_ru", "name_cn"])
            AuditLog.objects.create(
                actor=request.user,
                action="edit_category",
                target_model="Category",
                target_id=cat.pk,
                details={"code": cat.code, "name_ru": name_ru, "name_cn": name_cn},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Категория {cat.code} обновлена. / 商品分类 {cat.code} 已更新。")
        elif action == "delete_category":
            cat = get_object_or_404(Category, pk=request.POST.get("category_id"))
            if Product.objects.filter(category=cat).exists():
                messages.error(request, f"Категория {cat.code} используется в товарах и не может быть удалена. / 分类 {cat.code} 已关联商品，无法删除。")
                return redirect(back_url)
            code = cat.code
            cat_pk = cat.pk
            cat.delete()
            AuditLog.objects.create(
                actor=request.user,
                action="delete_category",
                target_model="Category",
                target_id=cat_pk,
                details={"code": code},
                ip_address=_client_ip(request),
            )
            messages.info(request, f"Категория {code} удалена. / 商品分类 {code} 已删除。")
        elif action == "edit_doc_type":
            dt = get_object_or_404(DocumentType, pk=request.POST.get("doc_type_id"))
            name_ru = (request.POST.get("name_ru") or "").strip()
            name_cn = (request.POST.get("name_cn") or "").strip()
            is_required = request.POST.get("is_required") == "on"
            if not name_ru or not name_cn:
                messages.error(request, "Укажите названия типа документа (RU и CN). / 请填写完整的中俄单证类型名称。")
                return redirect(back_url)
            dt.name_ru = name_ru
            dt.name_cn = name_cn
            dt.is_required = is_required
            dt.save(update_fields=["name_ru", "name_cn", "is_required"])
            AuditLog.objects.create(
                actor=request.user,
                action="edit_doc_type",
                target_model="DocumentType",
                target_id=dt.pk,
                details={"code": dt.code, "is_required": dt.is_required},
                ip_address=_client_ip(request),
            )
            messages.success(request, f"Тип документа {dt.code} обновлён. / 单证类型 {dt.code} 已更新。")
        elif action == "delete_doc_type":
            dt = get_object_or_404(DocumentType, pk=request.POST.get("doc_type_id"))
            if Document.objects.filter(doc_type=dt).exists():
                messages.error(request, f"Тип документа {dt.code} используется в заказах и не может быть удалён. / 单证类型 {dt.code} 已被使用，无法删除。")
                return redirect(back_url)
            code = dt.code
            dt_pk = dt.pk
            dt.delete()
            AuditLog.objects.create(
                actor=request.user,
                action="delete_doc_type",
                target_model="DocumentType",
                target_id=dt_pk,
                details={"code": code},
                ip_address=_client_ip(request),
            )
            messages.info(request, f"Тип документа {code} удалён. / 单证类型 {code} 已删除。")
        return redirect(back_url)
