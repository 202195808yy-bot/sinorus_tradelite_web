import csv
from django.contrib import messages
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from orders.models import Incident, Order
from .forms import PaymentConfirmForm
from .models import Payment


class AnalyticsView(RoleRequiredMixin, View):
    """P-20: Web-exclusive analytics dashboard + CSV export."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/analytics.html"

    def get(self, request):
        if request.GET.get("export") == "csv":
            resp = HttpResponse(content_type="text/csv; charset=utf-8")
            resp["Content-Disposition"] = 'attachment; filename="sinorus_analytics.csv"'
            writer = csv.writer(resp)
            writer.writerow(["Order", "Buyer", "Supplier", "Amount", "Currency", "Status"])
            for o in Order.objects.select_related("buyer_company", "supplier_company"):
                writer.writerow([o.number, o.buyer_company.name_ru, o.supplier_company.name_ru, o.total_amount, o.currency, o.status])
            return resp

        summary = Order.objects.aggregate(total_volume=Sum("total_amount"), total_count=Count("id"))
        by_status = Order.objects.values("status").annotate(cnt=Count("id"), amt=Sum("total_amount"))
        incidents_count = Incident.objects.count()
        return render(
            request,
            self.template_name,
            {"summary": summary, "by_status": by_status, "incidents_count": incidents_count},
        )


class PaymentListView(RoleRequiredMixin, View):
    """P-21: Invoices & payment confirmation."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/payment_list.html"

    def get(self, request):
        payments = Payment.objects.select_related("order", "confirmed_by").order_by("-updated_at")
        return render(request, self.template_name, {"payments": payments, "form": PaymentConfirmForm()})

    def post(self, request):
        confirm_id = request.POST.get("confirm_id")
        if confirm_id and request.user.role_code in ("buyer", "finance", "admin"):
            pay = get_object_or_404(Payment, pk=confirm_id)
            pay.status = Payment.Status.CONFIRMED
            pay.paid_at = timezone.now()
            pay.confirmed_by = request.user
            pay.save()
            messages.success(request, f"Платёж {pay.number} подтверждён.")
            return redirect("finance:payments")

        form = PaymentConfirmForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Счёт создан.")
            return redirect("finance:payments")
        return render(request, self.template_name, {"payments": Payment.objects.all(), "form": form})


class ReconciliationView(RoleRequiredMixin, View):
    """P-22: Per-order financial reconciliation."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "finance/reconciliation.html"

    def get(self, request, pk):
        order = get_object_or_404(Order.objects.select_related("buyer_company", "supplier_company"), pk=pk)
        payments = order.payments.all()
        paid_total = payments.filter(status=Payment.Status.CONFIRMED).aggregate(s=Sum("amount"))["s"] or 0
        balance = order.total_amount - paid_total
        return render(
            request,
            self.template_name,
            {"order": order, "payments": payments, "paid_total": paid_total, "balance": balance},
        )
