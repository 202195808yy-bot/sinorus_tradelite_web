from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import IncidentForm
from .models import Order, OrderStage


class OrderListView(LoginRequiredMixin, View):
    """P-11: Filterable registry of orders."""
    template_name = "orders/order_list.html"

    def get(self, request):
        status = request.GET.get("status", "")
        qs = Order.objects.select_related("buyer_company", "supplier_company").order_by("-created_at")
        if status:
            qs = qs.filter(status=status)
        return render(request, self.template_name, {"orders": qs[:50], "active_status": status})


class OrderDetailView(LoginRequiredMixin, View):
    """P-12: Order detail card with 6 fulfillment stages and linked tabs."""
    template_name = "orders/order_detail.html"

    def get(self, request, pk):
        order = get_object_or_404(
            Order.objects.select_related("buyer_company", "supplier_company", "request", "offer")
            .prefetch_related("stages", "shipments", "documents", "payments", "incidents"),
            pk=pk,
        )
        return render(request, self.template_name, {"order": order})

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        stage_id = request.POST.get("stage_id")
        if stage_id and request.user.role_code in ("supplier", "logistics", "admin"):
            stage = get_object_or_404(OrderStage, pk=stage_id, order=order)
            stage.status = OrderStage.Status.COMPLETED
            stage.actual_date = timezone.localdate()
            stage.actor = request.user
            stage.save()
            messages.success(request, f"Этап {stage.stage_code} отмечен как выполненный.")
        return redirect("orders:detail", pk=order.pk)


class IncidentView(RoleRequiredMixin, View):
    """P-13: Register and review order incidents."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "orders/incident_form.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        return render(
            request,
            self.template_name,
            {"order": order, "form": IncidentForm(), "incidents": order.incidents.all().order_by("-created_at")},
        )

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        form = IncidentForm(request.POST)
        if form.is_valid():
            inc = form.save(commit=False)
            inc.order = order
            inc.reporter = request.user
            inc.save()
            messages.warning(request, "Инцидент по заказу зарегистрирован.")
            return redirect("orders:incidents", pk=order.pk)
        return render(request, self.template_name, {"order": order, "form": form, "incidents": order.incidents.all()})
