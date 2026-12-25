from datetime import date
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from admin_panel.models import AuditLog
from comms.models import Notification
from .models import Incident, Order, OrderStage

API_STAGE_ALLOWED_ROLES = {
    "RFQ_CONFIRMED": ("buyer", "supplier", "admin"),
    "PRODUCTION": ("supplier", "admin"),
    "PACKAGING": ("supplier", "admin"),
    "DISPATCHED": ("supplier", "logistics", "admin"),
    "CUSTOMS": ("customs", "admin"),
    "DELIVERED": ("logistics", "buyer", "admin"),
    "SETTLED": ("finance", "buyer", "admin"),
}


class OrderStageSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStage
        fields = ("id", "order", "stage_code", "planned_date", "actual_date", "status", "version", "updated_at")


class IncidentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.number", read_only=True)
    reporter_name = serializers.SerializerMethodField()

    class Meta:
        model = Incident
        fields = (
            "id", "order", "order_number", "reporter", "reporter_name",
            "incident_type", "description", "photo_url", "status", "created_at", "resolved_at",
        )
        read_only_fields = ("reporter", "status", "created_at", "resolved_at")

    def get_reporter_name(self, obj):
        return obj.reporter.full_name or obj.reporter.username if obj.reporter_id else "—"


class OrderSerializer(serializers.ModelSerializer):
    stages = OrderStageSerializer(many=True, read_only=True)
    supplier_company_ru = serializers.CharField(source="supplier_company.name_ru", read_only=True)
    supplier_company_cn = serializers.CharField(source="supplier_company.name_cn", read_only=True)
    buyer_company_ru = serializers.CharField(source="buyer_company.name_ru", read_only=True)
    buyer_company_cn = serializers.CharField(source="buyer_company.name_cn", read_only=True)
    request_title = serializers.CharField(source="request.title", read_only=True)
    request_title_translated = serializers.SerializerMethodField()
    request_qty = serializers.DecimalField(source="request.qty", max_digits=14, decimal_places=3, read_only=True)
    request_unit = serializers.CharField(source="request.unit", read_only=True)
    incoterms = serializers.CharField(source="offer.incoterms", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id", "number", "request", "offer", "incoterms",
            "buyer_company", "buyer_company_ru", "buyer_company_cn",
            "supplier_company", "supplier_company_ru", "supplier_company_cn",
            "request_title", "request_title_translated", "request_qty", "request_unit",
            "total_amount", "currency", "status", "version", "signed_at", "created_at", "stages",
        )

    def get_request_title_translated(self, obj):
        rfq = getattr(obj, "request", None)
        if rfq is None:
            return ""
        tr = (rfq.title_translated or "").strip()
        if tr:
            return tr
        if not (rfq.title or "").strip():
            return ""
        from procurement.models import Request
        from procurement.views import _auto_translate_rfq_title
        tr = _auto_translate_rfq_title(rfq.title)
        if tr:
            Request.objects.filter(pk=rfq.pk).update(title_translated=tr)
            rfq.title_translated = tr
        return tr


class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.select_related(
        "request", "offer", "buyer_company", "supplier_company"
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
        if role == "admin":
            loc = (getattr(user, "locale", "") or "").lower()
            if loc.startswith("zh"):
                return qs.filter(Q(buyer_company__country="CN") | Q(supplier_company__country="CN"))
            if loc.startswith("ru"):
                return qs.filter(Q(buyer_company__country="RU") | Q(supplier_company__country="RU"))
        return qs

    @staticmethod
    def _derive_order_status(order: Order) -> str:
        if order.status in (Order.Status.CANCELLED, Order.Status.DISPUTED):
            return order.status
        stages = list(order.stages.all())
        done = {s.stage_code for s in stages if s.status == OrderStage.Status.COMPLETED}
        if stages and len(done) == len(stages) or "SETTLED" in done:
            return Order.Status.COMPLETED
        if "DELIVERED" in done:
            return Order.Status.DELIVERED
        if "CUSTOMS" in done:
            return Order.Status.CUSTOMS
        if "DISPATCHED" in done:
            return Order.Status.SHIPPED
        if order.signed_at or done:
            return Order.Status.IN_PROGRESS
        return Order.Status.CREATED

    def list(self, request, *args, **kwargs):
        # Sync order statuses with completed stage progression (created -> in_progress -> shipped -> customs -> delivered -> completed)
        for ord_obj in self.get_queryset().exclude(status__in=(Order.Status.COMPLETED, Order.Status.CANCELLED, Order.Status.DISPUTED)):
            expected = self._derive_order_status(ord_obj)
            if ord_obj.status != expected:
                Order.objects.filter(pk=ord_obj.pk).update(status=expected)
        return super().list(request, *args, **kwargs)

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

        role = getattr(request.user, "role_code", "")
        allowed = API_STAGE_ALLOWED_ROLES.get(stage.stage_code, ("supplier", "logistics", "admin"))
        if role not in allowed:
            return Response(
                {"detail": f"Role '{role}' is not permitted to complete stage {stage.stage_code}."},
                status=status.HTTP_403_FORBIDDEN,
            )

        ordered_stages = list(order.stages.all().order_by("planned_date", "id"))
        for prev in ordered_stages:
            if prev.pk == stage.pk:
                break
            if prev.status != OrderStage.Status.COMPLETED:
                return Response(
                    {
                        "detail": (
                            f"Сначала завершите предыдущий этап ({prev.stage_code}). / "
                            f"请先完成前置阶段（{prev.stage_code}），不可越级标记完成。"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if stage.stage_code == "DISPATCHED":
            if not order.shipments.exists():
                return Response(
                    {
                        "detail": (
                            "Нельзя завершить отгрузку: сначала добавьте партию отгрузки. / "
                            "无法完成批次发运：请先在「发运批次」中录入至少一条发运记录。"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if stage.stage_code == "CUSTOMS":
            from documents.models import Document, DocumentType
            required_types = list(DocumentType.objects.filter(is_required=True).order_by("code"))
            verified_ids = set(Document.objects.filter(order=order, status="verified").values_list("doc_type_id", flat=True))
            missing = [dt for dt in required_types if dt.id not in verified_ids]
            if missing:
                missing_ru = ", ".join(dt.name_ru or dt.code for dt in missing)
                missing_cn = "、".join(dt.name_cn or dt.code for dt in missing)
                return Response(
                    {
                        "detail": (
                            f"Нельзя завершить таможню: не проверены документы ({missing_ru}). / "
                            f"无法完成口岸报关：以下必需单证尚未核验通过（{missing_cn}）。"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if stage.stage_code == "SETTLED":
            if not order.payments.filter(status="confirmed").exists():
                return Response(
                    {
                        "detail": (
                            "Нельзя завершить расчёт: сначала подтвердите оплату в разделе «Финансы». / "
                            "无法完成财务结算与归档：请先由财务在「财务结算」中核销确认该订单款项。"
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        raw_date = (request.data.get("actual_date") or "").strip()
        try:
            actual_dt = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
        except ValueError:
            actual_dt = timezone.localdate()

        note = (request.data.get("note") or "").strip()
        photo_url = (request.data.get("photo_url") or "").strip()

        stage.status = OrderStage.Status.COMPLETED
        stage.actual_date = actual_dt
        stage.actor = request.user
        stage.version += 1
        stage.save()

        AuditLog.objects.create(
            actor=request.user,
            action="stage_completed",
            target_model="Order",
            target_id=order.pk,
            details={
                "order_number": order.number,
                "stage_code": stage.stage_code,
                "actual_date": str(actual_dt),
                "note": note,
                "photo_url": photo_url,
            },
        )

        new_status = self._derive_order_status(order)
        if order.status != new_status:
            order.status = new_status
            order.version += 1
            order.save(update_fields=["status", "version", "updated_at"])

        return Response(OrderStageSerializer(stage).data)


class IncidentViewSet(viewsets.ModelViewSet):
    """FR-020: Order incident registry & reporting API with automatic party notifications."""
    queryset = Incident.objects.select_related("order", "reporter").order_by("-created_at")
    serializer_class = IncidentSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        role = getattr(user, "role_code", "")
        if role in ("buyer", "supplier", "finance"):
            if user.company_id:
                qs = qs.filter(Q(order__buyer_company_id=user.company_id) | Q(order__supplier_company_id=user.company_id))
            else:
                return qs.none()
        order_id = self.request.query_params.get("order")
        if order_id and order_id.isdigit():
            qs = qs.filter(order_id=int(order_id))
        return qs

    def perform_create(self, serializer):
        role = getattr(self.request.user, "role_code", "")
        if role not in ("buyer", "supplier", "logistics", "customs", "admin"):
            raise PermissionDenied("Your role cannot report order incidents.")
        inc = serializer.save(reporter=self.request.user, status="open")
        photo_file = self.request.FILES.get("photo_file")
        if photo_file is not None:
            from catalog.models import UploadedImage
            from core.gcs import upload_bytes_to_gcs

            raw_bytes = photo_file.read()
            filename = getattr(photo_file, "name", f"inc_{inc.pk}.jpg")[:255]
            content_type = getattr(photo_file, "content_type", "image/jpeg") or "image/jpeg"
            gcs_url = upload_bytes_to_gcs(
                raw_bytes,
                folder="incident_photos",
                filename=filename,
                content_type=content_type,
            )
            if gcs_url:
                inc.photo_url = gcs_url
            else:
                img = UploadedImage.objects.create(
                    filename=filename,
                    content_type=content_type,
                    data=raw_bytes,
                    size_bytes=len(raw_bytes),
                    uploaded_by=self.request.user,
                )
                inc.photo_url = self.request.build_absolute_uri(f"/media/db/{img.pk}/")
            inc.save(update_fields=["photo_url"])
        affected_item = (self.request.data.get("affected_item") or "").strip()
        AuditLog.objects.create(
            actor=self.request.user,
            action="incident_reported",
            target_model="Order",
            target_id=inc.order_id,
            details={
                "order_number": inc.order.number,
                "incident_type": inc.incident_type,
                "affected_item": affected_item,
                "photo_url": inc.photo_url,
            },
        )
        recipients = {inc.order.buyer, inc.order.supplier} - {self.request.user, None}
        for recipient in recipients:
            Notification.objects.create(
                user=recipient,
                order=inc.order,
                ntype="incident",
                title=f"Инцидент по заказу {inc.order.number} / 订单异常预警：{inc.order.number}",
                body=f"{inc.incident_type}: {inc.description[:120]}" + (f" [{affected_item}]" if affected_item else ""),
            )

    @action(detail=True, methods=["post"], url_path="status")
    def update_status(self, request, pk=None):
        """Transition an incident: open -> in_progress -> resolved with audit trail and party notification."""
        role = getattr(request.user, "role_code", "")
        if role not in ("buyer", "supplier", "logistics", "customs", "admin"):
            raise PermissionDenied("Your role cannot update incident status.")
        inc = self.get_object()
        new_status = (request.data.get("status") or "").strip().lower()
        if new_status not in ("in_progress", "resolved"):
            return Response(
                {"detail": "Invalid status. Expected 'in_progress' or 'resolved'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if new_status == "resolved" and role not in ("buyer", "admin"):
            raise PermissionDenied(
                "Только покупатель (R1) или администратор (R6) может закрыть инцидент. / 仅买方 (R1) 或平台管理员 (R6) 可确认结案。"
            )
        resolution_note = (request.data.get("resolution_note") or "").strip()
        inc.status = new_status
        if new_status == "resolved":
            inc.resolved_at = timezone.now()
            if resolution_note and resolution_note not in inc.description:
                inc.description = f"{inc.description}\n[结论] {resolution_note}".strip()
        inc.save()

        AuditLog.objects.create(
            actor=request.user,
            action="incident_status_updated",
            target_model="Order",
            target_id=inc.order_id,
            details={
                "incident_id": inc.pk,
                "order_number": inc.order.number,
                "status": new_status,
                "resolution_note": resolution_note,
            },
        )
        recipients = {inc.order.buyer, inc.order.supplier, inc.reporter} - {request.user, None}
        for recipient in recipients:
            Notification.objects.create(
                user=recipient,
                order=inc.order,
                ntype="incident",
                title=(
                    f"Инцидент решён: {inc.order.number} / 异常已解决：{inc.order.number}"
                    if new_status == "resolved"
                    else f"Инцидент в работе: {inc.order.number} / 异常协商处理中：{inc.order.number}"
                ),
                body=resolution_note or inc.description[:120],
            )
        return Response(IncidentSerializer(inc).data)
