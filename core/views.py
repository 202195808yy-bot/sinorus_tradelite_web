from datetime import timedelta
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import connection
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from accounts.models import User
from catalog.models import Product
from comms.models import Notification
from documents.models import Document
from finance.models import Payment
from logistics.models import Shipment
from orders.models import Incident, Order
from procurement.models import Request
from procurement.views import _attach_rfq_i18n

COMMERCIAL_ROLES = ("buyer", "supplier", "finance", "admin")

LOCALE_TO_DJANGO_LANG = {
    User.Locale.RU: "ru",
    User.Locale.ZH: "zh-hans",
    User.Locale.EN: "en",
    "ru": "ru",
    "zh-hans": "zh-hans",
    "en": "en",
}

DJANGO_LANG_TO_USER_LOCALE = {
    "ru": User.Locale.RU,
    "zh-hans": User.Locale.ZH,
    "en": User.Locale.EN,
}


def _scoped_orders(user):
    """Scope orders to the user's company for buyer/supplier/finance; regional CN/RU scope for admins."""
    qs = Order.objects.all()
    role = getattr(user, "role_code", "")
    company_id = getattr(user, "company_id", None)
    if role in ("buyer", "supplier", "finance"):
        if not company_id:
            return Order.objects.none()
        qs = qs.filter(Q(buyer_company_id=company_id) | Q(supplier_company_id=company_id))
    elif role == "admin":
        loc = (getattr(user, "locale", "") or "").lower()
        if loc.startswith("zh"):
            qs = qs.filter(Q(buyer_company__country="CN") | Q(supplier_company__country="CN"))
        elif loc.startswith("ru"):
            qs = qs.filter(Q(buyer_company__country="RU") | Q(supplier_company__country="RU"))
    return qs


class DashboardView(LoginRequiredMixin, View):
    """P-01: Main dashboard with role-aware KPI cards, active shipments, expiring docs, and today's tasks."""
    template_name = "core/dashboard.html"

    def get(self, request):
        user = request.user
        role = user.role_code
        can_commercial = role in COMMERCIAL_ROLES
        today = timezone.localdate()
        expiring_cutoff = today + timedelta(days=30)

        orders_qs = _scoped_orders(user)
        active_orders_qs = orders_qs.exclude(status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED])
        active_orders = active_orders_qs.count()

        shipments_qs = Shipment.objects.filter(order__in=orders_qs)
        active_shipments_qs = shipments_qs.exclude(status="delivered")
        active_shipments = active_shipments_qs.count()

        docs_qs = Document.objects.filter(order__in=orders_qs).exclude(status="rejected")
        expiring_docs_qs = docs_qs.filter(expires_at__isnull=False, expires_at__lte=expiring_cutoff)
        expiring_docs = expiring_docs_qs.count()

        if can_commercial:
            pending_payments = (
                Payment.objects.filter(order__in=orders_qs, status=Payment.Status.PENDING)
                .aggregate(total=Sum("amount"))["total"]
                or 0
            )
        else:
            pending_payments = None

        from comms.scoping import scoped_notifications
        from core.feed import build_deal_events, compute_fm2_metrics

        fm2 = compute_fm2_metrics(orders_qs, role)
        overdue_tasks = fm2["overdue_tasks"]
        deal_events = build_deal_events(user, orders_qs, limit=12)

        unread_tasks = scoped_notifications(user).filter(is_read=False).count()
        open_incidents = Incident.objects.filter(order__in=orders_qs, status="open").count()

        recent_orders = orders_qs.select_related("buyer_company", "supplier_company").order_by("-created_at")[:6]
        active_shipment_list = active_shipments_qs.select_related("order", "carrier").order_by("-updated_at")[:5]
        expiring_doc_list = expiring_docs_qs.select_related("order", "doc_type").order_by("expires_at")[:5]
        recent_notifications = list(
            scoped_notifications(user)
            .select_related("order")
            .order_by("is_read", "-created_at")[:8]
        )
        lang = getattr(request, "LANGUAGE_CODE", "ru")
        _ntype_meta = {
            "new_offer": ("bg-success-subtle text-success", {"zh-hans": "报价", "en": "Offer", "ru": "Оффер"}),
            "new_rfq": ("bg-success-subtle text-success", {"zh-hans": "询价", "en": "RFQ", "ru": "RFQ"}),
            "offer_accepted": ("bg-success-subtle text-success", {"zh-hans": "中标", "en": "Awarded", "ru": "Выбор"}),
            "new_message": ("bg-primary-subtle text-primary", {"zh-hans": "消息", "en": "Chat", "ru": "Чат"}),
            "doc_uploaded": ("bg-info-subtle text-dark", {"zh-hans": "单证", "en": "Doc", "ru": "Док."}),
            "doc_verified": ("bg-success-subtle text-success", {"zh-hans": "单证", "en": "Doc", "ru": "Док."}),
            "doc_rejected": ("bg-danger-subtle text-danger", {"zh-hans": "驳回", "en": "Doc", "ru": "Док."}),
            "shipment": ("bg-info-subtle text-dark", {"zh-hans": "物流", "en": "Ship", "ru": "Логист."}),
            "incident": ("bg-danger-subtle text-danger", {"zh-hans": "异常", "en": "Alert", "ru": "Инцид."}),
            "payment_confirmed": ("bg-success-subtle text-success", {"zh-hans": "财务", "en": "Pay", "ru": "Оплата"}),
            "company_review": ("bg-warning-subtle text-dark", {"zh-hans": "审核", "en": "Review", "ru": "Проверка"}),
            "company_verified": ("bg-secondary-subtle text-dark", {"zh-hans": "认证", "en": "KYC", "ru": "Статус"}),
            "company_rejected": ("bg-danger-subtle text-danger", {"zh-hans": "驳回", "en": "Rejected", "ru": "Отказ"}),
        }
        for n in recent_notifications:
            badge_cls, labels = _ntype_meta.get(
                n.ntype, ("bg-secondary-subtle text-dark", {"zh-hans": "通知", "en": "Info", "ru": "Инфо"})
            )
            n.badge_cls = badge_cls
            n.type_label = labels.get(lang, labels["ru"])
            if n.order_id:
                if n.ntype == "new_message":
                    n.action_url = reverse("orders:chat", args=[n.order_id])
                    n.action_label = {"zh-hans": "去沟通", "en": "Open Chat", "ru": "В чат"}.get(lang, "В чат")
                elif n.ntype in ("doc_uploaded", "doc_verified", "doc_rejected"):
                    n.action_url = reverse("orders:documents", args=[n.order_id])
                    n.action_label = {"zh-hans": "看单证", "en": "Docs", "ru": "Документы"}.get(lang, "Документы")
                elif n.ntype == "incident":
                    n.action_url = reverse("orders:incidents", args=[n.order_id])
                    n.action_label = {"zh-hans": "看异常", "en": "Incidents", "ru": "Инциденты"}.get(lang, "Инциденты")
                else:
                    n.action_url = reverse("orders:detail", args=[n.order_id])
                    n.action_label = f"{n.order.number}"
            elif n.ntype in ("new_offer", "new_rfq"):
                n.action_url = reverse("procurement:list")
                n.action_label = {"zh-hans": "去比价", "en": "View RFQ", "ru": "К RFQ"}.get(lang, "К RFQ")
            elif n.ntype == "company_review":
                n.action_url = reverse("admin_panel:users") + "?tab=companies"
                n.action_label = {"zh-hans": "去审核", "en": "Review", "ru": "Проверить"}.get(lang, "Проверить")
            elif n.ntype == "company_verified":
                n.action_url = reverse("accounts:profile")
                n.action_label = {"zh-hans": "看资质", "en": "Profile", "ru": "Профиль"}.get(lang, "Профиль")
            else:
                n.action_url = ""
                n.action_label = ""

        active_tab = request.GET.get("tab", "orders")
        if active_tab not in ("orders", "tasks", "shipments", "docs", "events"):
            active_tab = "orders"

        # Compact order status breakdown for M0 visual progress strip
        status_counts = {
            row["status"]: row["cnt"]
            for row in orders_qs.values("status").annotate(cnt=Count("id"))
        }
        total_orders = sum(status_counts.values()) or 1
        order_status_breakdown = [
            {
                "code": code,
                "label": label,
                "count": status_counts.get(code, 0),
                "pct": round(status_counts.get(code, 0) * 100 / total_orders),
            }
            for code, label in Order.Status.choices
            if status_counts.get(code, 0) > 0
        ]

        return render(
            request,
            self.template_name,
            {
                "can_commercial": can_commercial,
                "active_orders": active_orders,
                "pending_payments": pending_payments,
                "expiring_docs": expiring_docs,
                "overdue_tasks": overdue_tasks,
                "deal_events": deal_events,
                "unread_tasks": unread_tasks,
                "open_incidents": open_incidents,
                "active_shipments": active_shipments,
                "recent_orders": recent_orders,
                "active_shipment_list": active_shipment_list,
                "expiring_doc_list": expiring_doc_list,
                "recent_notifications": recent_notifications,
                "active_tab": active_tab,
                "order_status_breakdown": order_status_breakdown,
                "today": today,
            },
        )


class GlobalSearchView(LoginRequiredMixin, View):
    """P-05: Role-aware global search across orders, shipments, documents, RFQs, catalog, and payments."""
    template_name = "core/search.html"

    VALID_SCOPES = ("all", "orders", "shipments", "documents", "rfqs", "products", "payments")

    def get(self, request):
        q = request.GET.get("q", "").strip()
        scope = request.GET.get("scope", "all").strip().lower()
        if scope not in self.VALID_SCOPES:
            scope = "all"

        role = request.user.role_code
        can_commercial = role in COMMERCIAL_ROLES
        can_trade_catalog = role in ("buyer", "supplier", "admin")
        can_ops_docs = role in ("buyer", "supplier", "logistics", "customs", "admin")
        if not can_trade_catalog and scope in ("rfqs", "products"):
            scope = "all"
        if not can_commercial and scope == "payments":
            scope = "all"
        if not can_ops_docs and scope in ("shipments", "documents"):
            scope = "all"

        orders_base = _scoped_orders(request.user)

        orders_qs = Order.objects.none()
        shipments_qs = Shipment.objects.none()
        documents_qs = Document.objects.none()
        rfqs_qs = Request.objects.none()
        products_qs = Product.objects.none()
        payments_qs = Payment.objects.none()

        if q:
            orders_qs = orders_base.filter(
                Q(number__icontains=q)
                | Q(buyer_company__name_ru__icontains=q)
                | Q(buyer_company__name_cn__icontains=q)
                | Q(supplier_company__name_ru__icontains=q)
                | Q(supplier_company__name_cn__icontains=q)
            ).select_related("buyer_company", "supplier_company")

            if can_ops_docs:
                shipments_qs = Shipment.objects.filter(order__in=orders_base).filter(
                    Q(number__icontains=q)
                    | Q(tracking_no__icontains=q)
                    | Q(vehicle_no__icontains=q)
                    | Q(order__number__icontains=q)
                ).select_related("order", "carrier")

                documents_qs = Document.objects.filter(order__in=orders_base).filter(
                    Q(doc_type__code__icontains=q)
                    | Q(doc_type__name_ru__icontains=q)
                    | Q(doc_type__name_cn__icontains=q)
                    | Q(file_hash__icontains=q)
                    | Q(order__number__icontains=q)
                ).select_related("order", "doc_type")

            if can_trade_catalog:
                rfq_base = Request.objects.all()
                if role == "buyer" and request.user.company_id:
                    rfq_base = rfq_base.filter(company_id=request.user.company_id)
                rfqs_qs = rfq_base.filter(
                    Q(number__icontains=q)
                    | Q(title__icontains=q)
                    | Q(title_translated__icontains=q)
                    | Q(category_code__icontains=q)
                )
                products_qs = Product.objects.filter(
                    Q(title_ru__icontains=q) | Q(title_cn__icontains=q) | Q(hs_code__icontains=q)
                ).select_related("category")

            if can_commercial:
                payments_qs = Payment.objects.filter(order__in=orders_base).filter(
                    Q(number__icontains=q) | Q(bank_ref__icontains=q) | Q(order__number__icontains=q)
                ).select_related("order")

        counts = {
            "orders": orders_qs.count() if q else 0,
            "shipments": shipments_qs.count() if (q and can_ops_docs) else 0,
            "documents": documents_qs.count() if (q and can_ops_docs) else 0,
            "rfqs": rfqs_qs.count() if (q and can_trade_catalog) else 0,
            "products": products_qs.count() if (q and can_trade_catalog) else 0,
            "payments": payments_qs.count() if (q and can_commercial) else 0,
        }
        total_hits = sum(counts.values())
        limit = 5 if scope == "all" else 30

        orders = list(orders_qs[:limit]) if (q and scope in ("all", "orders")) else []
        shipments = list(shipments_qs[:limit]) if (q and can_ops_docs and scope in ("all", "shipments")) else []
        documents = list(documents_qs[:limit]) if (q and can_ops_docs and scope in ("all", "documents")) else []
        rfqs = list(rfqs_qs[:limit]) if (q and can_trade_catalog and scope in ("all", "rfqs")) else []
        is_zh = getattr(request, "LANGUAGE_CODE", "ru") == "zh-hans"
        for r in rfqs:
            _attach_rfq_i18n(r, is_zh)
        products = list(products_qs[:limit]) if (q and can_trade_catalog and scope in ("all", "products")) else []
        payments = list(payments_qs[:limit]) if (q and can_commercial and scope in ("all", "payments")) else []

        return render(
            request,
            self.template_name,
            {
                "q": q,
                "scope": scope,
                "can_commercial": can_commercial,
                "can_trade_catalog": can_trade_catalog,
                "can_ops_docs": can_ops_docs,
                "orders": orders,
                "shipments": shipments,
                "documents": documents,
                "rfqs": rfqs,
                "products": products,
                "payments": payments,
                "counts": counts,
                "total_hits": total_hits,
            },
        )


class SwitchLanguageView(View):
    """M0 language switcher (FR-045): persists RU / ZH / EN preference in cookie, session, and user.locale."""

    def post(self, request):
        raw_lang = request.POST.get("lang", "ru").strip()
        django_lang = LOCALE_TO_DJANGO_LANG.get(raw_lang, "ru")
        translation.activate(django_lang)
        request.session["_language"] = django_lang

        if request.user.is_authenticated:
            user_locale = DJANGO_LANG_TO_USER_LOCALE.get(django_lang, User.Locale.RU)
            if request.user.locale != user_locale:
                request.user.locale = user_locale
                request.user.save(update_fields=["locale"])

        next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/"
        if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            next_url = "/"

        response = redirect(next_url)
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            django_lang,
            max_age=365 * 24 * 3600,
            samesite="Lax",
        )
        return response


class HealthCheckView(View):
    """Lightweight liveness/readiness endpoint for Docker and mobile clients."""

    def get(self, request):
        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            db_ok = False
        status_code = 200 if db_ok else 503
        return JsonResponse(
            {
                "status": "ok" if db_ok else "degraded",
                "service": "sinorus-tradelite-web",
                "database": "ok" if db_ok else "error",
            },
            status=status_code,
        )


def error_403(request, exception=None):
    return render(request, "403.html", status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)
