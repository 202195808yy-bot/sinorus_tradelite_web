from decimal import Decimal, InvalidOperation
import random
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from comms.models import Notification
from .models import Shipment, TrackingEvent
from .providers import get_provider, list_providers

VALID_TRANSPORT_MODES = ("truck", "rail", "sea", "air")
VALID_FREIGHT_CURRENCIES = ("CNY", "RUB", "USD")
BUYER_PAYS_INCOTERMS = {"EXW", "FCA", "FOB"}


def _default_freight_payer(order) -> str:
    incoterms = (getattr(getattr(order, "offer", None), "incoterms", "") or "").strip().upper()
    return "buyer" if incoterms in BUYER_PAYS_INCOTERMS else "supplier"


class TrackingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrackingEvent
        fields = ("id", "shipment", "event_at", "location", "status_code", "source", "payload")


class ShipmentSerializer(serializers.ModelSerializer):
    events = TrackingEventSerializer(many=True, read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    carrier_name_ru = serializers.CharField(source="carrier.name_ru", read_only=True)
    carrier_name_cn = serializers.CharField(source="carrier.name_cn", read_only=True)
    batch_index = serializers.SerializerMethodField()
    total_batches = serializers.SerializerMethodField()
    shipped_qty = serializers.SerializerMethodField()
    doc_ref = serializers.SerializerMethodField()
    transport_mode = serializers.SerializerMethodField()
    freight_cost = serializers.SerializerMethodField()
    freight_currency = serializers.SerializerMethodField()
    freight_payer = serializers.SerializerMethodField()
    dispatch_role = serializers.SerializerMethodField()
    latest_location = serializers.SerializerMethodField()
    latest_status_code = serializers.SerializerMethodField()

    class Meta:
        model = Shipment
        fields = (
            "id", "number", "order", "order_number", "carrier", "carrier_name_ru", "carrier_name_cn",
            "vehicle_no", "tracking_no", "departure_at", "status",
            "batch_index", "total_batches", "shipped_qty", "doc_ref",
            "transport_mode", "freight_cost", "freight_currency", "freight_payer",
            "dispatch_role", "latest_location", "latest_status_code",
            "events",
        )
        read_only_fields = ("number", "carrier")

    def _order_shipment_ids(self, obj):
        return list(
            Shipment.objects.filter(order_id=obj.order_id)
            .order_by("id")
            .values_list("id", flat=True)
        )

    def get_batch_index(self, obj):
        ids = self._order_shipment_ids(obj)
        try:
            return ids.index(obj.pk) + 1
        except ValueError:
            return 1

    def get_total_batches(self, obj):
        return max(len(self._order_shipment_ids(obj)), 1)

    def _dispatch_payload(self, obj):
        events = list(obj.events.all())
        if not events:
            return {}
        for ev in events:
            if (ev.status_code or "").upper() == "DEPARTED" and isinstance(ev.payload, dict):
                return ev.payload
        first_ev = min(events, key=lambda e: (e.event_at, e.id))
        return first_ev.payload if isinstance(first_ev.payload, dict) else {}

    def get_shipped_qty(self, obj):
        return str(self._dispatch_payload(obj).get("shipped_qty") or "").strip()

    def get_doc_ref(self, obj):
        return str(self._dispatch_payload(obj).get("doc_ref") or "").strip()

    def get_transport_mode(self, obj):
        mode = str(self._dispatch_payload(obj).get("transport_mode") or "truck").strip().lower()
        return mode if mode in VALID_TRANSPORT_MODES else "truck"

    def get_freight_cost(self, obj):
        return str(self._dispatch_payload(obj).get("freight_cost") or "").strip()

    def get_freight_currency(self, obj):
        cur = str(self._dispatch_payload(obj).get("freight_currency") or "CNY").strip().upper()
        return cur if cur in VALID_FREIGHT_CURRENCIES else "CNY"

    def get_freight_payer(self, obj):
        payer = str(self._dispatch_payload(obj).get("freight_payer") or "").strip().lower()
        if payer in ("buyer", "supplier"):
            return payer
        return _default_freight_payer(obj.order)

    def get_dispatch_role(self, obj):
        return getattr(obj.created_by, "role_code", "") if obj.created_by_id else ""

    def _latest_event(self, obj):
        events = list(obj.events.all())
        if not events:
            return None
        return max(events, key=lambda e: (e.event_at, e.id))

    def get_latest_location(self, obj):
        ev = self._latest_event(obj)
        return ev.location if ev else ""

    def get_latest_status_code(self, obj):
        ev = self._latest_event(obj)
        return ev.status_code if ev else ""


class ShipmentViewSet(viewsets.ModelViewSet):
    queryset = Shipment.objects.select_related("order__offer", "carrier", "created_by__role").prefetch_related("events").order_by("-updated_at")
    serializer_class = ShipmentSerializer

    def perform_create(self, serializer):
        from accounts.models import Company, User
        from finance.models import Payment

        user = self.request.user
        role_code = getattr(user, "role_code", "")
        if role_code not in ("supplier", "logistics", "admin"):
            raise PermissionDenied("Only suppliers (R2) or logistics operators (R3) can dispatch shipments.")
        now = timezone.now()
        num = f"SHP-{now.year}-{random.randint(1000, 9999)}"
        while Shipment.objects.filter(number=num).exists():
            num = f"SHP-{now.year}-{random.randint(1000, 9999)}"

        if role_code == "logistics" and user.company is not None:
            carrier = user.company
        else:
            carrier = (
                Company.objects.filter(employees__role__code="logistics").first()
                or user.company
                or Company.objects.first()
            )

        raw_tracking = (serializer.validated_data.get("tracking_no") or "").strip()
        tracking_no = raw_tracking or None

        shipment = serializer.save(
            number=num,
            carrier=carrier,
            tracking_no=tracking_no,
            created_by=user,
            status="in_transit",
            departure_at=serializer.validated_data.get("departure_at") or now,
        )
        shipped_qty = (self.request.data.get("shipped_qty") or "").strip()
        doc_ref = (self.request.data.get("doc_ref") or "").strip()
        raw_mode = (self.request.data.get("transport_mode") or "truck").strip().lower()
        transport_mode = raw_mode if raw_mode in VALID_TRANSPORT_MODES else "truck"
        raw_freight = str(self.request.data.get("freight_cost") or "").strip()
        freight_decimal = None
        freight_cost_str = ""
        if raw_freight:
            try:
                val = Decimal(raw_freight.replace(",", ""))
                if val > 0:
                    freight_decimal = val.quantize(Decimal("0.01"))
                    freight_cost_str = str(freight_decimal)
            except InvalidOperation:
                freight_cost_str = ""
        raw_cur = (self.request.data.get("freight_currency") or "CNY").strip().upper()
        freight_currency = raw_cur if raw_cur in VALID_FREIGHT_CURRENCIES else "CNY"
        raw_payer = (self.request.data.get("freight_payer") or "").strip().lower()
        freight_payer = raw_payer if raw_payer in ("buyer", "supplier") else _default_freight_payer(shipment.order)
        create_freight_invoice = str(self.request.data.get("create_freight_invoice") or "").strip().lower() in ("true", "1", "yes")

        mode_cn = {"truck": "公路汽运", "rail": "中俄铁路", "sea": "海运", "air": "空运"}.get(transport_mode, "公路汽运")
        mode_ru = {"truck": "Авто", "rail": "Ж/Д", "sea": "Море", "air": "Авиа"}.get(transport_mode, "Авто")
        batch_no = Shipment.objects.filter(order_id=shipment.order_id, id__lte=shipment.id).count()
        origin_cn = "工厂出货交接" if role_code == "supplier" else "跨境干线提货"
        origin_ru = "Выдача с фабрики" if role_code == "supplier" else "Забор логистом"
        qty_suffix = f" · {shipped_qty}" if shipped_qty else ""
        loc_ru = f"{origin_ru} · {mode_ru} · Партия {batch_no} ({shipment.number}){qty_suffix}"
        loc_cn = f"{origin_cn} · {mode_cn} · 第 {batch_no} 批 ({shipment.number}){qty_suffix}"
        TrackingEvent.objects.create(
            shipment=shipment,
            location=f"{loc_ru} / {loc_cn}",
            status_code="DEPARTED",
            source="mobile",
            created_by=user,
            payload={
                "shipped_qty": shipped_qty,
                "doc_ref": doc_ref,
                "batch_index": batch_no,
                "transport_mode": transport_mode,
                "freight_cost": freight_cost_str,
                "freight_currency": freight_currency,
                "freight_payer": freight_payer,
            },
        )

        if create_freight_invoice and freight_decimal is not None:
            frt_num = f"FRT-{now.year}-{random.randint(1000, 9999)}"
            while Payment.objects.filter(number=frt_num).exists():
                frt_num = f"FRT-{now.year}-{random.randint(1000, 9999)}"
            Payment.objects.create(
                order=shipment.order,
                number=frt_num,
                amount=freight_decimal,
                currency=freight_currency,
                method="bank_transfer",
                status=Payment.Status.PENDING,
                bank_ref=f"{shipment.number} · {transport_mode.upper()}",
            )

        notified_ids = {user.pk}
        freight_note = f" · 运费: {freight_cost_str} {freight_currency}" if freight_cost_str else ""
        if shipment.order.buyer_id and shipment.order.buyer_id not in notified_ids:
            notified_ids.add(shipment.order.buyer_id)
            Notification.objects.create(
                user=shipment.order.buyer,
                order=shipment.order,
                ntype="shipment",
                title=f"Партия {batch_no} ({shipment.number}) отгружена / 第 {batch_no} 批已发运（{mode_cn}）：{shipment.number}",
                body=f"Заказ {shipment.order.number}" + (f" · Кол-во/数量: {shipped_qty}" if shipped_qty else "") + (f" · Док/箱唛: {doc_ref}" if doc_ref else "") + freight_note,
            )
        if role_code == "supplier":
            for log_user in User.objects.filter(role__code="logistics", is_active=True)[:3]:
                if log_user.pk not in notified_ids:
                    notified_ids.add(log_user.pk)
                    Notification.objects.create(
                        user=log_user,
                        order=shipment.order,
                        ntype="shipment",
                        title=f"Забор партии {batch_no} ({shipment.number}) / 待提货发运（{mode_cn}）：第 {batch_no} 批 {shipment.number}",
                        body=f"Поставщик подготовил отгрузку по заказу {shipment.order.number} / 供应商已备妥出货交接，请绑定国际运单并跟进跨境干线{freight_note}",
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
