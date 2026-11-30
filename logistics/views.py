from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import TrackingEventForm
from .models import Shipment


class ShipmentListView(RoleRequiredMixin, View):
    """P-14: Registry of shipments and border crossings."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "finance", "admin")
    template_name = "logistics/shipment_list.html"

    def get(self, request):
        shipments = Shipment.objects.select_related("order", "carrier").order_by("-updated_at")[:50]
        return render(request, self.template_name, {"shipments": shipments})


class ShipmentDetailView(RoleRequiredMixin, View):
    """P-15: Shipment detail and route tracking timeline."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "logistics/shipment_detail.html"

    def get(self, request, pk):
        shipment = get_object_or_404(Shipment.objects.select_related("order", "carrier"), pk=pk)
        events = shipment.events.order_by("-event_at")
        return render(
            request,
            self.template_name,
            {"shipment": shipment, "events": events, "form": TrackingEventForm()},
        )

    def post(self, request, pk):
        shipment = get_object_or_404(Shipment, pk=pk)
        form = TrackingEventForm(request.POST)
        if form.is_valid() and request.user.role_code in ("supplier", "logistics", "admin"):
            ev = form.save(commit=False)
            ev.shipment = shipment
            ev.created_by = request.user
            ev.save()
            shipment.status = ev.status_code.lower()
            shipment.save(update_fields=["status"])
            messages.success(request, "Событие трекинга добавлено.")
            return redirect("logistics:detail", pk=shipment.pk)
        return render(request, self.template_name, {"shipment": shipment, "events": shipment.events.all(), "form": form})
