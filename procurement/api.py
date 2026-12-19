from datetime import timedelta
import random
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from orders.models import Order, OrderStage
from orders.api import OrderSerializer
from .models import Offer, Request

SEVEN_STAGES = (
    "RFQ_CONFIRMED",
    "PRODUCTION",
    "PACKAGING",
    "DISPATCHED",
    "CUSTOMS",
    "DELIVERED",
    "SETTLED",
)


class RequestSerializer(serializers.ModelSerializer):
    company_name_ru = serializers.CharField(source="company.name_ru", read_only=True)
    company_name_cn = serializers.CharField(source="company.name_cn", read_only=True)
    title_translated = serializers.SerializerMethodField()

    class Meta:
        model = Request
        fields = "__all__"
        read_only_fields = ("buyer", "company", "number", "title_translated")

    def get_title_translated(self, obj):
        tr = (obj.title_translated or "").strip()
        if tr:
            return tr
        if not (obj.title or "").strip():
            return ""
        from procurement.views import _auto_translate_rfq_title
        tr = _auto_translate_rfq_title(obj.title)
        if tr:
            Request.objects.filter(pk=obj.pk).update(title_translated=tr)
            obj.title_translated = tr
        return tr


class RequestViewSet(viewsets.ModelViewSet):
    queryset = Request.objects.select_related("buyer", "company").order_by("-created_at")
    serializer_class = RequestSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        role = getattr(user, "role_code", "")
        if role == "buyer":
            return qs.filter(company_id=user.company_id) if user.company_id else qs.none()
        if role == "supplier":
            return qs.filter(Q(status__in=["open", "quoted"]) | Q(offers__supplier_company_id=user.company_id)).distinct()
        if role == "finance":
            return qs.filter(Q(company_id=user.company_id) | Q(order__supplier_company_id=user.company_id)).distinct()
        return qs

    def perform_create(self, serializer):
        from procurement.views import _auto_translate_rfq_title
        now = timezone.now()
        num = f"RFQ-{now.year}-{random.randint(1000, 9999)}"
        while Request.objects.filter(number=num).exists():
            num = f"RFQ-{now.year}-{random.randint(1000, 9999)}"
        company = getattr(self.request.user, "company", None)
        if company is None:
            from accounts.models import Company
            company = Company.objects.first()
        title_val = serializer.validated_data.get("title", "")
        tr = _auto_translate_rfq_title(title_val)
        serializer.save(buyer=self.request.user, company=company, number=num, title_translated=tr)

    @action(detail=True, methods=["get"])
    def compare_offers(self, request, pk=None):
        rfq = self.get_object()
        offers = rfq.offers.select_related("supplier_company").order_by("price", "lead_days")
        return Response(OfferSerializer(offers, many=True).data)


class OfferSerializer(serializers.ModelSerializer):
    supplier_company_ru = serializers.CharField(source="supplier_company.name_ru", read_only=True)
    supplier_company_cn = serializers.CharField(source="supplier_company.name_cn", read_only=True)

    class Meta:
        model = Offer
        fields = "__all__"
        read_only_fields = ("supplier", "supplier_company")


class OfferViewSet(viewsets.ModelViewSet):
    queryset = Offer.objects.select_related("request", "supplier_company").order_by("price")
    serializer_class = OfferSerializer

    def perform_create(self, serializer):
        from rest_framework.exceptions import PermissionDenied, ValidationError
        from comms.models import Notification

        user = self.request.user
        if getattr(user, "role_code", "") != "supplier":
            raise PermissionDenied("Only suppliers (R2) can submit commercial offers.")
        rfq = serializer.validated_data["request"]
        if user.company_id and rfq.company_id == user.company_id:
            raise ValidationError("Cannot submit an offer on your own company's RFQ.")
        offer = serializer.save(supplier=user, supplier_company=user.company)
        if rfq.status == Request.Status.OPEN:
            rfq.status = Request.Status.QUOTED
            rfq.save(update_fields=["status", "updated_at"])
        if rfq.buyer_id:
            Notification.objects.create(
                user=rfq.buyer,
                ntype="new_offer",
                title=f"Новая оферта по {rfq.number} / 收到新报价：{rfq.number}",
                body=f"{offer.price} {offer.currency} · {offer.incoterms} · {offer.lead_days} дн.",
            )

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def confirm(self, request, pk=None):
        offer = self.get_object()
        rfq = offer.request
        if hasattr(rfq, "order"):
            return Response({"detail": "Order already exists for this RFQ."}, status=status.HTTP_409_CONFLICT)

        now = timezone.now()
        order = Order.objects.create(
            number=f"ORD-{now.year}-{rfq.id:04d}",
            request=rfq,
            offer=offer,
            buyer=rfq.buyer,
            supplier=offer.supplier,
            buyer_company=rfq.company,
            supplier_company=offer.supplier_company,
            total_amount=offer.price,
            currency=offer.currency,
            status=Order.Status.IN_PROGRESS,
            signed_at=now,
        )
        offer.status = Offer.Status.ACCEPTED
        offer.version += 1
        offer.save(update_fields=["status", "version", "updated_at"])
        rfq.offers.exclude(id=offer.id).update(status=Offer.Status.REJECTED)
        rfq.status = Request.Status.CONFIRMED
        rfq.version += 1
        rfq.save(update_fields=["status", "version", "updated_at"])

        base = now.date()
        for idx, code in enumerate(SEVEN_STAGES):
            OrderStage.objects.create(
                order=order,
                stage_code=code,
                planned_date=base + timedelta(days=(idx + 1) * 3),
                actual_date=base if idx == 0 else None,
                status=OrderStage.Status.COMPLETED if idx == 0 else OrderStage.Status.PENDING,
                actor=rfq.buyer if idx == 0 else None,
            )

        data = OrderSerializer(order).data
        data["signature_sha256"] = request.data.get("signature_sha256", "")
        return Response(data, status=status.HTTP_201_CREATED)
