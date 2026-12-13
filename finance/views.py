import csv
from decimal import Decimal
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from comms.models import Notification
from core.permissions import RoleRequiredMixin
from orders.models import Incident, Order
from .forms import PaymentConfirmForm
from .models import Payment


class AnalyticsView(RoleRequiredMixin, View):
    """P-20: Web-exclusive analytics dashboard with Chart.js datasets + UTF-8 CSV export."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/analytics.html"

    def get(self, request):
        if request.GET.get("export") == "csv":
            resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
            resp["Content-Disposition"] = 'attachment; filename="sinorus_analytics.csv"'
            writer = csv.writer(resp)
            writer.writerow(["Order", "Buyer", "Supplier", "Amount", "Currency", "Status"])
            for o in Order.objects.select_related("buyer_company", "supplier_company").order_by("-created_at"):
                writer.writerow([o.number, o.buyer_company.name_ru, o.supplier_company.name_ru, o.total_amount, o.currency, o.status])
            return resp

        summary = Order.objects.aggregate(total_volume=Sum("total_amount"), total_count=Count("id"))
        by_status = list(Order.objects.values("status").annotate(cnt=Count("id"), amt=Sum("total_amount")).order_by("status"))
        pay_by_status = list(Payment.objects.values("status").annotate(cnt=Count("id"), amt=Sum("amount")).order_by("status"))
        confirmed_paid = Payment.objects.filter(status=Payment.Status.CONFIRMED).aggregate(s=Sum("amount"))["s"] or Decimal("0")
        incidents_count = Incident.objects.count()

        chart_data = {
            "order_labels": [row["status"] for row in by_status],
            "order_amounts": [float(row["amt"] or 0) for row in by_status],
            "order_counts": [row["cnt"] for row in by_status],
            "pay_labels": [row["status"] for row in pay_by_status],
            "pay_amounts": [float(row["amt"] or 0) for row in pay_by_status],
        }

        return render(
            request,
            self.template_name,
            {
                "summary": summary,
                "by_status": by_status,
                "pay_by_status": pay_by_status,
                "confirmed_paid": confirmed_paid,
                "incidents_count": incidents_count,
                "chart_data": chart_data,
            },
        )


class PaymentListView(RoleRequiredMixin, View):
    """P-21: Invoices & payment confirmation with filter/search and RBAC."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/payment_list.html"

    def _filtered_payments(self, request):
        status = request.GET.get("status", "").strip()
        q = request.GET.get("q", "").strip()
        qs = Payment.objects.select_related("order", "confirmed_by").order_by("-updated_at")
        if status:
            qs = qs.filter(status=status)
        if q:
            qs = qs.filter(Q(number__icontains=q) | Q(order__number__icontains=q) | Q(bank_ref__icontains=q))
        return qs[:50], status, q

    def get(self, request):
        payments, active_status, q = self._filtered_payments(request)
        return render(
            request,
            self.template_name,
            {
                "payments": payments,
                "form": PaymentConfirmForm(),
                "status_choices": Payment.Status.choices,
                "active_status": active_status,
                "q": q,
            },
        )

    @transaction.atomic
    def post(self, request):
        confirm_id = request.POST.get("confirm_id")
        if confirm_id:
            if request.user.role_code not in ("buyer", "finance", "admin"):
                raise PermissionDenied("Недостаточно прав для подтверждения оплаты.")
            pay = get_object_or_404(Payment.objects.select_related("order__supplier"), pk=confirm_id)
            if pay.status != Payment.Status.CONFIRMED:
                pay.status = Payment.Status.CONFIRMED
                pay.paid_at = timezone.now()
                pay.confirmed_by = request.user
                pay.version = F("version") + 1
                pay.save(update_fields=["status", "paid_at", "confirmed_by", "version", "updated_at"])
                if pay.order.supplier_id and pay.order.supplier_id != request.user.pk:
                    Notification.objects.create(
                        user=pay.order.supplier,
                        order=pay.order,
                        ntype="payment_confirmed",
                        title=f"Оплата по счёту {pay.number} подтверждена",
                        body=f"Подтверждён платёж {pay.amount} {pay.currency} по заказу {pay.order.number}.",
                    )
                messages.success(request, f"Платёж {pay.number} подтверждён. / 付款 {pay.number} 已确认。")
            return redirect("finance:payments")

        form = PaymentConfirmForm(request.POST)
        if form.is_valid():
            pay = form.save()
            messages.success(request, f"Счёт {pay.number} создан. / 账单 {pay.number} 已创建。")
            return redirect("finance:payments")

        payments, active_status, q = self._filtered_payments(request)
        return render(
            request,
            self.template_name,
            {
                "payments": payments,
                "form": form,
                "status_choices": Payment.Status.choices,
                "active_status": active_status,
                "q": q,
            },
        )


class ReconciliationView(RoleRequiredMixin, View):
    """P-22: Per-order financial reconciliation."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/reconciliation.html"

    def get(self, request, pk):
        order = get_object_or_404(Order.objects.select_related("buyer_company", "supplier_company"), pk=pk)
        payments = order.payments.select_related("confirmed_by").order_by("-updated_at")
        paid_total = payments.filter(status=Payment.Status.CONFIRMED).aggregate(s=Sum("amount"))["s"] or Decimal("0")
        pending_total = payments.filter(status__in=[Payment.Status.PENDING, Payment.Status.PARTIAL]).aggregate(s=Sum("amount"))["s"] or Decimal("0")
        balance = order.total_amount - paid_total
        paid_pct = min(100, int((paid_total / order.total_amount) * 100)) if order.total_amount else 0
        return render(
            request,
            self.template_name,
            {
                "order": order,
                "payments": payments,
                "paid_total": paid_total,
                "pending_total": pending_total,
                "balance": balance,
                "paid_pct": paid_pct,
            },
        )
