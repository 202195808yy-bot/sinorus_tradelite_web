from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import ShipmentCreateForm, TrackingEventForm
from .models import Shipment


def _next_shipment_number() -> str:
    year = timezone.now().year
    seq = Shipment.objects.count() + 901
    while True:
        candidate = f"PL-{year}-{seq:04d}"
        if not Shipment.objects.filter(number=candidate).exists():
            return candidate
        seq += 1


class ShipmentListView(RoleRequiredMixin, View):
    """P-14: Registry of shipments and border crossings with search/filter."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "finance", "admin")
    template_name = "logistics/shipment_list.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        status = request.GET.get("status", "").strip()
        qs = Shipment.objects.select_related("order", "carrier").order_by("-updated_at")
        if status:
            qs = qs.filter(status=status)
        if q:
            qs = qs.filter(
                Q(number__icontains=q)
                | Q(order__number__icontains=q)
                | Q(tracking_no__icontains=q)
                | Q(vehicle_no__icontains=q)
                | Q(carrier__name_ru__icontains=q)
            )
        return render(
            request,
            self.template_name,
            {"shipments": qs[:50], "q": q, "active_status": status},
        )


class ShipmentCreateView(RoleRequiredMixin, View):
    """Create a new cross-border shipment batch for an order."""
    allowed_roles = ("supplier", "logistics", "admin")
    template_name = "logistics/shipment_form.html"

    def get(self, request):
        initial = {}
        order_id = request.GET.get("order")
        if order_id:
            initial["order"] = order_id
        return render(request, self.template_name, {"form": ShipmentCreateForm(initial=initial)})

    def post(self, request):
        form = ShipmentCreateForm(request.POST)
        if form.is_valid():
            sh = form.save(commit=False)
            sh.number = _next_shipment_number()
            sh.carrier = request.user.company
            sh.created_by = request.user
            sh.status = "prepared"
            sh.save()
            messages.success(request, f"Партия отгрузки {sh.number} создана. / 物流批次 {sh.number} 已创建。")
            return redirect("logistics:detail", pk=sh.pk)
        return render(request, self.template_name, {"form": form})


class ShipmentDetailView(RoleRequiredMixin, View):
    """P-15: Shipment detail and route tracking timeline."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "logistics/shipment_detail.html"

    def get(self, request, pk):
        shipment = get_object_or_404(Shipment.objects.select_related("order", "carrier"), pk=pk)
        events = shipment.events.select_related("created_by").order_by("-event_at")
        return render(
            request,
            self.template_name,
            {"shipment": shipment, "events": events, "form": TrackingEventForm()},
        )

    @transaction.atomic
    def post(self, request, pk):
        shipment = get_object_or_404(Shipment, pk=pk)
        if request.user.role_code not in ("supplier", "logistics", "customs", "admin"):
            raise PermissionDenied("Недостаточно прав для обновления трекинга.")

        form = TrackingEventForm(request.POST)
        if form.is_valid():
            ev = form.save(commit=False)
            ev.shipment = shipment
            ev.created_by = request.user
            ev.save()

            now = timezone.now()
            shipment.status = ev.status_code.lower()
            update_fields = ["status", "version", "updated_at"]
            if ev.status_code == "DISPATCHED" and not shipment.departure_at:
                shipment.departure_at = now
                update_fields.append("departure_at")
            elif ev.status_code == "DELIVERED":
                shipment.arrival_at = now
                update_fields.append("arrival_at")
            shipment.version = F("version") + 1
            shipment.save(update_fields=update_fields)

            messages.success(request, "Событие трекинга добавлено. / 物流轨迹节点已更新。")
            return redirect("logistics:detail", pk=shipment.pk)

        events = shipment.events.select_related("created_by").order_by("-event_at")
        return render(request, self.template_name, {"shipment": shipment, "events": events, "form": form})
