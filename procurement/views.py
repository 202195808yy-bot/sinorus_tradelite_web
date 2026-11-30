from datetime import timedelta
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from orders.models import Order, OrderStage
from .forms import OfferSubmitForm, RFQCreateForm
from .models import Offer, Request


class RFQListView(RoleRequiredMixin, View):
    """P-08: List of Requests for Quotation (RFQ)."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "procurement/rfq_list.html"

    def get(self, request):
        rfqs = Request.objects.select_related("buyer", "company").order_by("-created_at")[:50]
        return render(request, self.template_name, {"rfqs": rfqs})


class RFQCreateView(RoleRequiredMixin, View):
    """P-09: Create new RFQ (Buyer only)."""
    allowed_roles = ("buyer", "admin")
    template_name = "procurement/rfq_form.html"

    def get(self, request):
        return render(request, self.template_name, {"form": RFQCreateForm()})

    def post(self, request):
        form = RFQCreateForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.buyer = request.user
            obj.company = request.user.company
            obj.number = f"TR-{timezone.now().year}-{Request.objects.count() + 1001}"
            obj.save()
            messages.success(request, f"Запрос цены {obj.number} создан.")
            return redirect("procurement:list")
        return render(request, self.template_name, {"form": form})


class OfferCompareView(RoleRequiredMixin, View):
    """P-10: Submit supplier offer or compare & accept offer to create an Order."""
    allowed_roles = ("buyer", "supplier", "admin")
    template_name = "procurement/offer_compare.html"

    def get(self, request, pk):
        rfq = get_object_or_404(Request, pk=pk)
        offers = rfq.offers.select_related("supplier", "supplier_company").order_by("price")
        return render(
            request,
            self.template_name,
            {"rfq": rfq, "offers": offers, "offer_form": OfferSubmitForm()},
        )

    @transaction.atomic
    def post(self, request, pk):
        rfq = get_object_or_404(Request, pk=pk)
        action = request.POST.get("action")
        if action == "accept_offer" and request.user.role_code in ("buyer", "admin"):
            offer = get_object_or_404(Offer, pk=request.POST.get("offer_id"), request=rfq)
            offer.status = Offer.Status.ACCEPTED
            offer.save(update_fields=["status"])
            rfq.status = Request.Status.CONFIRMED
            rfq.save(update_fields=["status"])
            order = Order.objects.create(
                number=f"ORD-{timezone.now().year}-{Order.objects.count() + 1001}",
                request=rfq,
                offer=offer,
                buyer=rfq.buyer,
                supplier=offer.supplier,
                buyer_company=rfq.company,
                supplier_company=offer.supplier_company,
                total_amount=offer.price,
                currency=offer.currency,
            )
            today = timezone.localdate()
            for idx, scode in enumerate(["RFQ_CONFIRMED", "PRODUCTION", "PACKAGING", "DISPATCHED", "CUSTOMS", "DELIVERED"]):
                OrderStage.objects.create(
                    order=order,
                    stage_code=scode,
                    planned_date=today + timedelta(days=(idx + 1) * 3),
                )
            messages.success(request, f"Предложение подтверждено. Создан заказ {order.number}.")
            return redirect("orders:detail", pk=order.pk)

        form = OfferSubmitForm(request.POST)
        if form.is_valid() and request.user.role_code in ("supplier", "admin"):
            offer = form.save(commit=False)
            offer.request = rfq
            offer.supplier = request.user
            offer.supplier_company = request.user.company
            offer.save()
            rfq.status = Request.Status.QUOTED
            rfq.save(update_fields=["status"])
            messages.success(request, "Коммерческое предложение отправлено.")
            return redirect("procurement:offers", pk=rfq.pk)

        offers = rfq.offers.select_related("supplier", "supplier_company").order_by("price")
        return render(request, self.template_name, {"rfq": rfq, "offers": offers, "offer_form": form})
