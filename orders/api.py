from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Order, OrderStage


class OrderStageSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStage
        fields = ("id", "order", "stage_code", "planned_date", "actual_date", "status", "version", "updated_at")


class OrderSerializer(serializers.ModelSerializer):
    stages = OrderStageSerializer(many=True, read_only=True)
    supplier_company_ru = serializers.CharField(source="supplier_company.name_ru", read_only=True)
    supplier_company_cn = serializers.CharField(source="supplier_company.name_cn", read_only=True)
    buyer_company_ru = serializers.CharField(source="buyer_company.name_ru", read_only=True)
    request_title = serializers.CharField(source="request.title", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id", "number", "request", "offer",
            "buyer_company", "buyer_company_ru",
            "supplier_company", "supplier_company_ru", "supplier_company_cn",
            "request_title", "total_amount", "currency", "status", "version", "signed_at", "stages",
        )


class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.select_related(
        "request", "buyer_company", "supplier_company"
    ).prefetch_related("stages").order_by("-created_at")
    serializer_class = OrderSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        role = getattr(user, "role_code", "")
        if role in ("buyer", "supplier", "finance"):
            if user.company_id:
                return qs.filter(Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id))
            return qs.none()
        return qs

    @action(detail=True, methods=["post"])
    def sign(self, request, pk=None):
        order = self.get_object()
        order.signed_at = timezone.now()
        if order.status == Order.Status.CREATED:
            order.status = Order.Status.IN_PROGRESS
        order.version += 1
        order.save(update_fields=["signed_at", "status", "version", "updated_at"])
        data = OrderSerializer(order).data
        data["signature_sha256"] = request.data.get("signature_sha256") or request.data.get("signatureSha256", "")
        return Response(data)

    @action(detail=True, methods=["post"], url_path="stages/(?P<stage_code>[^/.]+)/complete")
    def complete_stage(self, request, pk=None, stage_code=None):
        order = self.get_object()
        stage = order.stages.filter(stage_code=stage_code).first()
        if not stage:
            return Response({"detail": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if stage.status == OrderStage.Status.COMPLETED:
            return Response({"detail": "Stage already completed"}, status=status.HTTP_409_CONFLICT)

        stage.status = OrderStage.Status.COMPLETED
        stage.actual_date = timezone.now().date()
        stage.actor = request.user
        stage.version += 1
        stage.save()

        remaining = order.stages.exclude(status=OrderStage.Status.COMPLETED).count()
        new_status = Order.Status.COMPLETED if remaining == 0 else Order.Status.IN_PROGRESS
        if order.status != new_status:
            order.status = new_status
            order.version += 1
            order.save(update_fields=["status", "version", "updated_at"])

        return Response(OrderStageSerializer(stage).data)
