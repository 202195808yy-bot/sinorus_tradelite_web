import csv
from decimal import Decimal
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone, translation
from django.views import View

from comms.models import Notification
from core.permissions import RoleRequiredMixin
from core.views import _scoped_orders
from orders.models import Incident, Order
from .forms import PaymentConfirmForm
from .models import Payment


class AnalyticsView(RoleRequiredMixin, View):
    """P-20 (M9): Company-scoped analytics dashboard with Chart.js datasets + UTF-8 CSV export."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/analytics.html"

    def get(self, request):
        orders_qs = _scoped_orders(request.user)
        payments_qs = Payment.objects.filter(order__in=orders_qs)

        if request.GET.get("export") == "csv":
            resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
            resp["Content-Disposition"] = 'attachment; filename="sinorus_analytics.csv"'
            writer = csv.writer(resp)
            writer.writerow(["Order", "Buyer", "Supplier", "Amount", "Currency", "Status"])
            for o in orders_qs.select_related("buyer_company", "supplier_company").order_by("-created_at"):
                writer.writerow([o.number, o.buyer_company.name_ru, o.supplier_company.name_ru, o.total_amount, o.currency, o.status])
            return resp

        summary = orders_qs.aggregate(total_volume=Sum("total_amount"), total_count=Count("id"))
        by_status = list(orders_qs.values("status").annotate(cnt=Count("id"), amt=Sum("total_amount")).order_by("status"))
        pay_by_status = list(payments_qs.values("status").annotate(cnt=Count("id"), amt=Sum("amount")).order_by("status"))
        confirmed_paid = payments_qs.filter(status=Payment.Status.CONFIRMED).aggregate(s=Sum("amount"))["s"] or Decimal("0")
        incidents_count = Incident.objects.filter(order__in=orders_qs).count()

        cookie_lang = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        current_lang = cookie_lang if cookie_lang in ("ru", "zh-hans", "en") else (translation.get_language() or "ru")
        is_zh = current_lang == "zh-hans"

        def _pick(pair_label):
            if " / " in pair_label:
                ru, cn = pair_label.split(" / ", 1)
                return cn.strip() if is_zh else ru.strip()
            return pair_label

        order_status_map = {code: _pick(lbl) for code, lbl in Order.Status.choices}
        pay_status_map = {code: _pick(lbl) for code, lbl in Payment.Status.choices}

        for row in by_status:
            row["status_label"] = order_status_map.get(row["status"], row["status"])
        for row in pay_by_status:
            row["status_label"] = pay_status_map.get(row["status"], row["status"])

        total_volume = summary.get("total_volume") or Decimal("0")
        collection_rate = round(float(confirmed_paid) * 100 / float(total_volume), 1) if total_volume > 0 else 0

        chart_data = {
            "order_labels": [row["status_label"] for row in by_status],
            "order_amounts": [float(row["amt"] or 0) for row in by_status],
            "order_counts": [row["cnt"] for row in by_status],
            "pay_labels": [row["status_label"] for row in pay_by_status],
            "pay_amounts": [float(row["amt"] or 0) for row in pay_by_status],
            "order_dataset_label": "订单金额 (CNY)" if is_zh else "Сумма заказов (CNY)",
        }

        return render(
            request,
            self.template_name,
            {
                "summary": summary,
                "by_status": by_status,
                "pay_by_status": pay_by_status,
                "confirmed_paid": confirmed_paid,
                "collection_rate": collection_rate,
                "incidents_count": incidents_count,
                "chart_data": chart_data,
            },
        )


class PaymentListView(RoleRequiredMixin, View):
    """P-21 (M10): Company-scoped, paginated invoices & payment confirmation with CSV export."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/payment_list.html"

    def _filtered_payments_qs(self, request):
        status = request.GET.get("status", "").strip()
        q = request.GET.get("q", "").strip()
        orders_qs = _scoped_orders(request.user)
        qs = Payment.objects.filter(order__in=orders_qs).select_related("order", "confirmed_by").order_by("-updated_at")
        if status:
            qs = qs.filter(status=status)
        if q:
            qs = qs.filter(Q(number__icontains=q) | Q(order__number__icontains=q) | Q(bank_ref__icontains=q))
        return qs, status, q

    def _export_csv(self, qs):
        resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
        resp["Content-Disposition"] = 'attachment; filename="sinorus_payments.csv"'
        writer = csv.writer(resp)
        writer.writerow(["Invoice", "Order", "Amount", "Currency", "Method", "Bank Ref", "Status", "Paid At"])
        for p in qs[:500]:
            writer.writerow([
                p.number,
                p.order.number,
                p.amount,
                p.currency,
                p.method,
                p.bank_ref,
                p.status,
                p.paid_at.isoformat() if p.paid_at else "",
            ])
        return resp

    def get(self, request):
        qs, active_status, q = self._filtered_payments_qs(request)
        if request.GET.get("export") == "csv":
            return self._export_csv(qs)
        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))
        form = PaymentConfirmForm()
        form.fields["order"].queryset = _scoped_orders(request.user).exclude(status=Order.Status.CANCELLED)
        return render(
            request,
            self.template_name,
            {
                "payments": page_obj,
                "page_obj": page_obj,
                "total_payments": paginator.count,
                "form": form,
                "status_choices": Payment.Status.choices,
                "active_status": active_status,
                "q": q,
            },
        )

    @transaction.atomic
    def post(self, request):
        confirm_id = request.POST.get("confirm_id")
        if confirm_id:
            if request.user.role_code not in ("buyer", "finance"):
                raise PermissionDenied("Подтверждать оплату может только финансовый специалист или покупатель.")
            pay = get_object_or_404(
                Payment.objects.filter(order__in=_scoped_orders(request.user)).select_related("order__supplier"),
                pk=confirm_id,
            )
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

        if request.user.role_code not in ("supplier", "finance"):
            raise PermissionDenied("Выставлять счета может только поставщик или финансовый специалист.")
        form = PaymentConfirmForm(request.POST)
        form.fields["order"].queryset = _scoped_orders(request.user).exclude(status=Order.Status.CANCELLED)
        if form.is_valid():
            pay = form.save()
            messages.success(request, f"Счёт {pay.number} создан. / 账单 {pay.number} 已创建。")
            return redirect("finance:payments")

        qs, active_status, q = self._filtered_payments_qs(request)
        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))
        return render(
            request,
            self.template_name,
            {
                "payments": page_obj,
                "page_obj": page_obj,
                "total_payments": paginator.count,
                "form": form,
                "status_choices": Payment.Status.choices,
                "active_status": active_status,
                "q": q,
            },
        )


class ReconciliationView(RoleRequiredMixin, View):
    """P-22 (M10): Per-order financial reconciliation."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/reconciliation.html"

    def get(self, request, pk):
        order = get_object_or_404(
            _scoped_orders(request.user).select_related("buyer_company", "supplier_company"),
            pk=pk,
        )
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


class InvoicePrintView(RoleRequiredMixin, View):
    """FR-033: Printable bilingual commercial invoice (save to PDF via browser print)."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/invoice_print.html"

    def get(self, request, pk):
        payment = get_object_or_404(
            Payment.objects.filter(order__in=_scoped_orders(request.user)).select_related(
                "order", "order__buyer_company", "order__supplier_company", "confirmed_by"
            ),
            pk=pk,
        )
        return render(
            request,
            self.template_name,
            {"payment": payment, "order": payment.order, "today": timezone.localdate()},
        )
