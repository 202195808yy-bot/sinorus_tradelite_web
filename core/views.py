from datetime import timedelta
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import connection
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import redirect, render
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
    """Scope orders to the user's company for buyer/supplier/finance roles; full visibility for logistics/customs/admin."""
    qs = Order.objects.all()
    role = getattr(user, "role_code", "")
    company_id = getattr(user, "company_id", None)
    if role in ("buyer", "supplier", "finance"):
        if not company_id:
            return Order.objects.none()
        qs = qs.filter(Q(buyer_company_id=company_id) | Q(supplier_company_id=company_id))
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

        unread_tasks = Notification.objects.filter(user=user, is_read=False).count()
        open_incidents = Incident.objects.filter(order__in=orders_qs, status="open").count()

        recent_orders = orders_qs.select_related("buyer_company", "supplier_company").order_by("-created_at")[:6]
        active_shipment_list = active_shipments_qs.select_related("order", "carrier").order_by("-updated_at")[:5]
        expiring_doc_list = expiring_docs_qs.select_related("order", "doc_type").order_by("expires_at")[:5]
        recent_notifications = (
            Notification.objects.filter(user=user)
            .select_related("order")
            .order_by("is_read", "-created_at")[:6]
        )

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
                "unread_tasks": unread_tasks,
                "open_incidents": open_incidents,
                "active_shipments": active_shipments,
                "recent_orders": recent_orders,
                "active_shipment_list": active_shipment_list,
                "expiring_doc_list": expiring_doc_list,
                "recent_notifications": recent_notifications,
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

        orders = Order.objects.none()
        shipments = Shipment.objects.none()
        documents = Document.objects.none()
        rfqs = Request.objects.none()
        products = Product.objects.none()
        payments = Payment.objects.none()

        if q:
            if scope in ("all", "orders"):
                orders = orders_base.filter(
                    Q(number__icontains=q)
                    | Q(buyer_company__name_ru__icontains=q)
                    | Q(buyer_company__name_cn__icontains=q)
                    | Q(supplier_company__name_ru__icontains=q)
                    | Q(supplier_company__name_cn__icontains=q)
                ).select_related("buyer_company", "supplier_company")[:20]

            if can_ops_docs and scope in ("all", "shipments"):
                shipments = Shipment.objects.filter(order__in=orders_base).filter(
                    Q(number__icontains=q)
                    | Q(tracking_no__icontains=q)
                    | Q(vehicle_no__icontains=q)
                    | Q(order__number__icontains=q)
                ).select_related("order", "carrier")[:20]

            if can_ops_docs and scope in ("all", "documents"):
                documents = Document.objects.filter(order__in=orders_base).filter(
                    Q(doc_type__code__icontains=q)
                    | Q(doc_type__name_ru__icontains=q)
                    | Q(doc_type__name_cn__icontains=q)
                    | Q(file_hash__icontains=q)
                    | Q(order__number__icontains=q)
                ).select_related("order", "doc_type")[:20]

            if can_trade_catalog:
                if scope in ("all", "rfqs"):
                    rfq_qs = Request.objects.all()
                    if role == "buyer" and request.user.company_id:
                        rfq_qs = rfq_qs.filter(company_id=request.user.company_id)
                    rfqs = rfq_qs.filter(
                        Q(number__icontains=q) | Q(title__icontains=q) | Q(category_code__icontains=q)
                    )[:20]
                if scope in ("all", "products"):
                    products = Product.objects.filter(
                        Q(title_ru__icontains=q) | Q(title_cn__icontains=q) | Q(hs_code__icontains=q)
                    ).select_related("category")[:20]

            if can_commercial and scope in ("all", "payments"):
                payments = Payment.objects.filter(order__in=orders_base).filter(
                    Q(number__icontains=q) | Q(bank_ref__icontains=q) | Q(order__number__icontains=q)
                ).select_related("order")[:20]

        total_hits = (
            orders.count()
            + shipments.count()
            + documents.count()
            + rfqs.count()
            + products.count()
            + payments.count()
        )
        return render(
            request,
            self.template_name,
            {
                "q": q,
                "scope": scope,
                "can_commercial": can_commercial,
                "orders": orders,
                "shipments": shipments,
                "documents": documents,
                "rfqs": rfqs,
                "products": products,
                "payments": payments,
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
