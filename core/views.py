from datetime import timedelta
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Sum
from django.shortcuts import render
from django.utils import timezone
from django.views import View

from catalog.models import Product
from comms.models import Notification
from documents.models import Document
from finance.models import Payment
from orders.models import Order
from procurement.models import Request


class DashboardView(LoginRequiredMixin, View):
    """P-01: Main dashboard with KPI cards and today's tasks."""
    template_name = "core/dashboard.html"

    def get(self, request):
        today = timezone.localdate()
        expiring_cutoff = today + timedelta(days=30)
        active_orders = Order.objects.exclude(status__in=["completed", "cancelled"]).count()
        pending_payments = Payment.objects.filter(status="pending").aggregate(total=Sum("amount"))["total"] or 0
        expiring_docs = Document.objects.filter(expires_at__isnull=False, expires_at__lte=expiring_cutoff).count()
        unread_tasks = Notification.objects.filter(user=request.user, is_read=False).count()
        recent_orders = Order.objects.select_related("buyer_company", "supplier_company").order_by("-created_at")[:6]
        recent_notifications = Notification.objects.filter(user=request.user).order_by("-created_at")[:6]
        return render(
            request,
            self.template_name,
            {
                "active_orders": active_orders,
                "pending_payments": pending_payments,
                "expiring_docs": expiring_docs,
                "unread_tasks": unread_tasks,
                "recent_orders": recent_orders,
                "recent_notifications": recent_notifications,
            },
        )


class GlobalSearchView(LoginRequiredMixin, View):
    """P-05: Global search across orders, RFQs, and catalog products."""
    template_name = "core/search.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        orders = Order.objects.none()
        rfqs = Request.objects.none()
        products = Product.objects.none()
        if q:
            orders = Order.objects.filter(
                Q(number__icontains=q)
                | Q(buyer_company__name_ru__icontains=q)
                | Q(supplier_company__name_ru__icontains=q)
            ).select_related("buyer_company", "supplier_company")[:20]
            rfqs = Request.objects.filter(Q(number__icontains=q) | Q(title__icontains=q))[:20]
            products = Product.objects.filter(
                Q(title_ru__icontains=q) | Q(title_cn__icontains=q) | Q(hs_code__icontains=q)
            )[:20]
        return render(
            request,
            self.template_name,
            {"q": q, "orders": orders, "rfqs": rfqs, "products": products},
        )


def error_403(request, exception=None):
    return render(request, "403.html", status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)
