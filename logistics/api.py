import random
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from comms.models import Notification
from .models import Shipment, TrackingEvent
from .providers import get_provider, list_providers


class TrackingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrackingEvent
        fields = ("id", "shipment", "event_at", "location", "status_code", "source", "payload")


class ShipmentSerializer(serializers.ModelSerializer):
    events = TrackingEventSerializer(many=True, read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    carrier_name_ru = serializers.CharField(source="carrier.name_ru", read_only=True)

    class Meta:
        model = Shipment
        fields = (
            "id", "number", "order", "order_number", "carrier", "carrier_name_ru",
            "vehicle_no", "tracking_no", "departure_at", "status", "events",
        )
        read_only_fields = ("number", "carrier")


class ShipmentViewSet(viewsets.ModelViewSet):
    queryset = Shipment.objects.select_related("order", "carrier").prefetch_related("events").order_by("-updated_at")
    serializer_class = ShipmentSerializer

    def perform_create(self, serializer):
        user = self.request.user
        if getattr(user, "role_code", "") not in ("supplier", "logistics", "admin"):
            raise PermissionDenied("Only suppliers (R2) or logistics operators (R3) can dispatch shipments.")
        now = timezone.now()
        num = f"SHP-{now.year}-{random.randint(1000, 9999)}"
        while Shipment.objects.filter(number=num).exists():
            num = f"SHP-{now.year}-{random.randint(1000, 9999)}"
        carrier = user.company
        if carrier is None:
            from accounts.models import Company
            carrier = Company.objects.first()
        shipment = serializer.save(
            number=num,
            carrier=carrier,
            created_by=user,
            status="in_transit",
            departure_at=serializer.validated_data.get("departure_at") or now,
        )
        shipped_qty = (self.request.data.get("shipped_qty") or "").strip()
        doc_ref = (self.request.data.get("doc_ref") or "").strip()
        TrackingEvent.objects.create(
            shipment=shipment,
            location=f"Отгрузка партии {shipment.number}" + (f" · {shipped_qty}" if shipped_qty else ""),
            status_code="DEPARTED",
            source="mobile",
            created_by=user,
            payload={"shipped_qty": shipped_qty, "doc_ref": doc_ref},
        )
        if shipment.order.buyer_id and shipment.order.buyer_id != user.pk:
            Notification.objects.create(
                user=shipment.order.buyer,
                order=shipment.order,
                ntype="shipment",
                title=f"Партия {shipment.number} отгружена / 订单批次已发货：{shipment.number}",
                body=f"Заказ {shipment.order.number}" + (f" · Кол-во/数量: {shipped_qty}" if shipped_qty else "") + (f" · Док/单证: {doc_ref}" if doc_ref else ""),
            )

    @action(detail=True, methods=["post"])
    def add_event(self, request, pk=None):
        if getattr(request.user, "role_code", "") not in ("logistics", "customs", "admin"):
            raise PermissionDenied("Only logistics (R3), customs (R4), or admin can report tracking milestones.")
        shipment = self.get_object()
        status_code = (request.data.get("status_code") or "IN_TRANSIT").strip().upper()
        event = TrackingEvent.objects.create(
            shipment=shipment,
            location=request.data.get("location", "Checkpoint"),
            status_code=status_code,
            source=request.data.get("source", "mobile"),
            created_by=request.user,
        )
        if status_code == "DELIVERED" and shipment.status != "delivered":
            shipment.status = "delivered"
            shipment.arrival_at = timezone.now()
            shipment.save(update_fields=["status", "arrival_at", "updated_at"])
        return Response(TrackingEventSerializer(event).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def providers(self, request):
        """Return reserved third-party carrier tracking adapters and config status."""
        return Response({"providers": list_providers()})

    @action(detail=True, methods=["post"])
    def sync_carrier(self, request, pk=None):
        """Bind tracking_no and pull milestones via reserved third-party carrier adapter."""
        if getattr(request.user, "role_code", "") not in ("logistics", "customs", "admin"):
            raise PermissionDenied("Only logistics (R3), customs (R4), or admin can sync carrier tracking.")
        shipment = self.get_object()
        provider_code = (request.data.get("provider") or "17track").strip().lower()
        provider = get_provider(provider_code)
        if provider is None:
            return Response(
                {"detail": f"不支持的第三方物流接口：{provider_code} / Неподдерживаемый провайдер: {provider_code}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        incoming_no = (request.data.get("tracking_no") or "").strip()
        tracking_no = incoming_no or (shipment.tracking_no or "").strip()
        if not tracking_no:
            return Response(
                {"detail": "请先填写第三方运单号 / Укажите трек-номер перевозчика"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if incoming_no and incoming_no != (shipment.tracking_no or ""):
            if Shipment.objects.filter(tracking_no=incoming_no).exclude(pk=shipment.pk).exists():
                return Response(
                    {"detail": "该运单号已绑定其他发运批次 / Этот трек-номер уже привязан к другой партии"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            shipment.tracking_no = incoming_no
            shipment.save(update_fields=["tracking_no", "updated_at"])

        if not provider.is_configured():
            return Response(
                {
                    "synced": False,
                    "configured": False,
                    "provider": provider.code,
                    "tracking_no": tracking_no,
                    "created_count": 0,
                    "detail": (
                        f"运单号 {tracking_no} 已绑定；当前环境未配置 {provider.display_name_zh} API 密钥，暂由人工上报轨迹"
                        f" / Трек-номер {tracking_no} сохранён; API-ключ {provider.display_name_ru} не настроен, используется ручной ввод"
                    ),
                },
                status=status.HTTP_200_OK,
            )

        fetched = provider.fetch_events(tracking_no)
        created_count = 0
        for item in fetched:
            exists = TrackingEvent.objects.filter(
                shipment=shipment,
                status_code=item.status_code,
                location=item.location,
                source=f"api:{provider.code}",
            ).exists()
            if not exists:
                TrackingEvent.objects.create(
                    shipment=shipment,
                    location=item.location,
                    status_code=item.status_code,
                    source=f"api:{provider.code}",
                    created_by=request.user,
                    payload=item.raw_payload,
                )
                created_count += 1
                if item.status_code.upper() == "DELIVERED" and shipment.status != "delivered":
                    shipment.status = "delivered"
                    shipment.arrival_at = timezone.now()
                    shipment.save(update_fields=["status", "arrival_at", "updated_at"])

        return Response(
            {
                "synced": True,
                "configured": True,
                "provider": provider.code,
                "tracking_no": tracking_no,
                "created_count": created_count,
                "detail": (
                    f"已从 {provider.display_name_zh} 同步 {created_count} 条轨迹节点"
                    f" / Синхронизировано событий ({provider.display_name_ru}): {created_count}"
                ),
            },
            status=status.HTTP_200_OK,
        )
