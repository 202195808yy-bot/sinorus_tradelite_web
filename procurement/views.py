from datetime import timedelta
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from catalog.models import Product
from core.permissions import RoleRequiredMixin
from orders.models import Order, OrderStage
from .forms import OfferSubmitForm, RFQCreateForm
from .models import Offer, Request


def _next_unique_number(model_cls, prefix: str) -> str:
    year = timezone.now().year
    seq = model_cls.objects.count() + 1001
    while True:
        candidate = f"{prefix}-{year}-{seq}"
        if not model_cls.objects.filter(number=candidate).exists():
            return candidate
        seq += 1


class RFQListView(RoleRequiredMixin, View):
    """P-08: List of Requests for Quotation (RFQ) with status filter and search."""
    allowed_roles = ("buyer", "supplier", "finance", "admin")
    template_name = "procurement/rfq_list.html"

    def get(self, request):
        status_filter = request.GET.get("status", "").strip()
        q = request.GET.get("q", "").strip()
        qs = (
            Request.objects.select_related("buyer", "company")
            .annotate(offers_count=Count("offers"))
            .order_by("-created_at")
        )
        if status_filter:
            qs = qs.filter(status=status_filter)
        if q:
            qs = qs.filter(Q(number__icontains=q) | Q(title__icontains=q) | Q(category_code__icontains=q))
        return render(
            request,
            self.template_name,
            {
                "rfqs": qs[:50],
                "status_choices": Request.Status.choices,
                "active_status": status_filter,
                "q": q,
            },
        )


class RFQCreateView(RoleRequiredMixin, View):
    """P-09: Create new RFQ (Buyer / Admin), optionally pre-filled from a catalog product."""
    allowed_roles = ("buyer", "admin")
    template_name = "procurement/rfq_form.html"

    def _initial_from_product(self, request):
        product_id = request.GET.get("product")
        if not product_id:
            return {}
        product = Product.objects.select_related("category").filter(pk=product_id).first()
        if not product:
            return {}
        return {
            "title": product.title_ru,
            "category_code": product.category.code,
            "unit": product.unit,
            "qty": product.moq,
            "qty_min": product.moq,
        }

    def get(self, request):
        form = RFQCreateForm(initial=self._initial_from_product(request))
        return render(request, self.template_name, {"form": form})

    def post(self, request):
        form = RFQCreateForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.buyer = request.user
            obj.company = request.user.company
            obj.number = _next_unique_number(Request, "TR")
            obj.save()
            messages.success(request, f"Запрос цены {obj.number} создан. / 询价单 {obj.number} 已发布。")
            return redirect("procurement:offers", pk=obj.pk)
        return render(request, self.template_name, {"form": form})


class OfferCompareView(RoleRequiredMixin, View):
    """P-10: Submit supplier offer or compare & accept offer to create an Order."""
    allowed_roles = ("buyer", "supplier", "admin")
    template_name = "procurement/offer_compare.html"

    def _build_context(self, request, rfq, offer_form=None):
        sort = request.GET.get("sort", "price")
        order_field = "lead_days" if sort == "lead_days" else "price"
        offers = list(rfq.offers.select_related("supplier", "supplier_company").order_by(order_field, "price"))
        best_price = min((o.price for o in offers), default=None)
        best_lead_days = min((o.lead_days for o in offers), default=None)
        linked_order = Order.objects.filter(request=rfq).first()
        can_submit_offer = (
            request.user.role_code in ("supplier", "admin")
            and rfq.status not in (Request.Status.CONFIRMED, Request.Status.CLOSED, Request.Status.CANCELLED)
            and linked_order is None
        )
        return {
            "rfq": rfq,
            "offers": offers,
            "best_price": best_price,
            "best_lead_days": best_lead_days,
            "sort": sort,
            "linked_order": linked_order,
            "can_submit_offer": can_submit_offer,
            "offer_form": offer_form or OfferSubmitForm(initial={"currency": rfq.currency, "incoterms": rfq.incoterms}),
        }

    def get(self, request, pk):
        rfq = get_object_or_404(Request.objects.select_related("buyer", "company"), pk=pk)
        return render(request, self.template_name, self._build_context(request, rfq))

    @transaction.atomic
    def post(self, request, pk):
        rfq = get_object_or_404(Request.objects.select_related("buyer", "company"), pk=pk)
        action = request.POST.get("action")

        if action == "accept_offer" and request.user.role_code in ("buyer", "admin"):
            existing_order = Order.objects.filter(request=rfq).first()
            if existing_order or rfq.status == Request.Status.CONFIRMED:
                messages.warning(request, "По данному RFQ уже подтверждено предложение. / 该询价单已选定报价。")
                if existing_order:
                    return redirect("orders:detail", pk=existing_order.pk)
                return redirect("procurement:offers", pk=rfq.pk)

            offer = get_object_or_404(Offer, pk=request.POST.get("offer_id"), request=rfq)
            if rfq.company_id == offer.supplier_company_id:
                messages.error(
                    request,
                    "Покупатель и поставщик должны относиться к разным компаниям. / 采购方与供应方不能为同一企业。",
                )
                return redirect("procurement:offers", pk=rfq.pk)

            offer.status = Offer.Status.ACCEPTED
            offer.save(update_fields=["status", "updated_at"])
            rfq.offers.exclude(pk=offer.pk).filter(status=Offer.Status.SENT).update(status=Offer.Status.REJECTED)
            rfq.status = Request.Status.CONFIRMED
            rfq.save(update_fields=["status", "updated_at"])

            order = Order.objects.create(
                number=_next_unique_number(Order, "ORD"),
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
            messages.success(request, f"Предложение подтверждено. Создан заказ {order.number}. / 已确认报价并生成订单 {order.number}。")
            return redirect("orders:detail", pk=order.pk)

        if request.user.role_code in ("supplier", "admin"):
            if rfq.status in (Request.Status.CONFIRMED, Request.Status.CLOSED, Request.Status.CANCELLED):
                messages.warning(request, "Приём предложений по этому RFQ закрыт. / 该询价单已关闭报价。")
                return redirect("procurement:offers", pk=rfq.pk)
            form = OfferSubmitForm(request.POST)
            if form.is_valid():
                offer = form.save(commit=False)
                offer.request = rfq
                offer.supplier = request.user
                offer.supplier_company = request.user.company
                offer.save()
                if rfq.status in (Request.Status.DRAFT, Request.Status.OPEN):
                    rfq.status = Request.Status.QUOTED
                    rfq.save(update_fields=["status", "updated_at"])
                messages.success(request, "Коммерческое предложение отправлено. / 供应商报价已提交。")
                return redirect("procurement:offers", pk=rfq.pk)
            return render(request, self.template_name, self._build_context(request, rfq, offer_form=form))

        messages.error(request, "Операция недоступна для вашей роли. / 当前角色无权执行该操作。")
        return redirect("procurement:offers", pk=rfq.pk)
