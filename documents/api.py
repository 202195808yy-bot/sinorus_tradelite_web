import hashlib
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from logistics.models import Shipment, TrackingEvent
from orders.models import Order
from .models import Document, DocumentType
from .rules import can_role_upload_doc_type, owner_label_for_doc_type


class DocumentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentType
        fields = ("id", "code", "name_ru", "name_cn", "is_required")


class DocumentSerializer(serializers.ModelSerializer):
    doc_type_code = serializers.CharField(source="doc_type.code", read_only=True)
    type_code = serializers.CharField(source="doc_type.code", read_only=True)
    type_name_ru = serializers.CharField(source="doc_type.name_ru", read_only=True)
    type_name_cn = serializers.CharField(source="doc_type.name_cn", read_only=True)
    is_required = serializers.BooleanField(source="doc_type.is_required", read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    download_url = serializers.SerializerMethodField()
    verified_by_name = serializers.SerializerMethodField()
    days_until_expiry = serializers.SerializerMethodField()
    is_expiring_soon = serializers.SerializerMethodField()
    is_expired = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = (
            "id", "order", "order_number", "shipment",
            "doc_type", "doc_type_code", "type_code", "type_name_ru", "type_name_cn", "is_required",
            "file_url", "download_url", "file_hash", "size_kb", "status",
            "expires_at", "days_until_expiry", "is_expiring_soon", "is_expired",
            "verified_by_name", "uploaded_at",
        )

    def get_download_url(self, obj):
        if obj.file_url and obj.file_url.startswith(("http://", "https://")):
            return obj.file_url
        if obj.file:
            request = self.context.get("request")
            url = obj.file.url
            return request.build_absolute_uri(url) if request else url
        return obj.file_url or ""

    def get_verified_by_name(self, obj):
        if not obj.verified_by:
            return ""
        return obj.verified_by.full_name or obj.verified_by.username

    def get_days_until_expiry(self, obj):
        if not obj.expires_at:
            return None
        return (obj.expires_at - date.today()).days

    def get_is_expiring_soon(self, obj):
        days = self.get_days_until_expiry(obj)
        return days is not None and 0 <= days <= 30

    def get_is_expired(self, obj):
        days = self.get_days_until_expiry(obj)
        return days is not None and days < 0


class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.select_related("order", "doc_type", "verified_by").order_by("-uploaded_at")
    serializer_class = DocumentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    UPLOAD_ALLOWED_ROLES = {"buyer", "supplier", "logistics"}
    SCAN_ALLOWED_ROLES = {"supplier", "logistics", "customs"}

    def _scoped_orders(self, user):
        qs = Order.objects.all()
        role = getattr(user, "role_code", "")
        if role in ("buyer", "supplier", "finance"):
            if user.company_id:
                qs = qs.filter(Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id))
            else:
                qs = qs.none()
        return qs

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        role = getattr(user, "role_code", "")
        if role in ("buyer", "supplier", "finance"):
            if user.company_id:
                qs = qs.filter(
                    Q(order__buyer_company_id=user.company_id)
                    | Q(order__supplier_company_id=user.company_id)
                )
            else:
                qs = qs.none()

        order_id = self.request.query_params.get("order")
        if order_id:
            qs = qs.filter(order_id=order_id)

        if getattr(self, "action", None) == "list":
            candidates = list(
                qs.values("id", "order_id", "doc_type_id", "status", "uploaded_at").order_by("-uploaded_at")
            )
            winners = {}
            for d in candidates:
                key = (d["order_id"], d["doc_type_id"])
                cur = winners.get(key)
                if cur is None:
                    winners[key] = d
                elif cur["status"] != "verified" and d["status"] == "verified":
                    winners[key] = d
                elif cur["status"] == d["status"] and d["uploaded_at"] and (
                    not cur["uploaded_at"] or d["uploaded_at"] > cur["uploaded_at"]
                ):
                    winners[key] = d
            qs = qs.filter(pk__in=[d["id"] for d in winners.values()])

        expiring_days = self.request.query_params.get("expiring")
        if expiring_days:
            try:
                days = int(expiring_days)
                cutoff = date.today() + timedelta(days=days)
                qs = qs.filter(expires_at__isnull=False, expires_at__lte=cutoff)
            except ValueError:
                pass
        return qs

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)

    @action(detail=False, methods=["get"])
    def types(self, request):
        """Return all document types for FM5 upload & completeness checklist."""
        qs = DocumentType.objects.all().order_by("-is_required", "id")
        return Response(DocumentTypeSerializer(qs, many=True).data)

    @action(detail=False, methods=["post"])
    def upload(self, request):
        """FR-022: Upload document (real multipart file or metadata) with strict RBAC."""
        role = getattr(request.user, "role_code", "")
        if role not in self.UPLOAD_ALLOWED_ROLES:
            return Response(
                {"detail": "Загрузка документов доступна только покупателю, поставщику и логистическому партнёру. / 仅采购商、供应商和物流服务商可上传单证（报关代理仅负责核验）。"},
                status=status.HTTP_403_FORBIDDEN,
            )

        scoped_orders = self._scoped_orders(request.user)
        order_id = request.data.get("order")
        order = scoped_orders.filter(id=order_id).first() if order_id else scoped_orders.first()
        if not order:
            return Response({"detail": "Order not found or out of scope."}, status=status.HTTP_404_NOT_FOUND)

        doc_type_id = request.data.get("doc_type") or request.data.get("type")
        doc_type = DocumentType.objects.filter(id=doc_type_id).first() or DocumentType.objects.first()
        if not doc_type:
            return Response({"detail": "No DocumentType configured."}, status=status.HTTP_400_BAD_REQUEST)

        if not can_role_upload_doc_type(role, doc_type.code):
            owner_ru = owner_label_for_doc_type(doc_type.code, "ru")
            owner_cn = owner_label_for_doc_type(doc_type.code, "zh-hans")
            return Response(
                {
                    "detail": (
                        f"Документ «{doc_type.name_ru}» загружает: {owner_ru}. / "
                        f"「{doc_type.name_cn or doc_type.name_ru}」应由{owner_cn}上传，当前角色无权上传该类型单证。"
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        uploaded_file = request.FILES.get("file")
        local_file_to_save = None
        if uploaded_file is not None:
            from core.gcs import upload_bytes_to_gcs

            raw_bytes = uploaded_file.read()
            if not raw_bytes:
                return Response(
                    {"detail": "Загружаемый файл пуст. / 上传的文件为空，请重新选择有效单证文件。"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            uploaded_file.seek(0)
            file_hash = hashlib.sha256(raw_bytes).hexdigest()
            size_kb = max(1, (len(raw_bytes) + 1023) // 1024)
            gcs_url = upload_bytes_to_gcs(
                raw_bytes,
                folder=f"documents/{order.number}",
                filename=uploaded_file.name,
                content_type=getattr(uploaded_file, "content_type", "") or "application/octet-stream",
            )
            if gcs_url:
                file_url = gcs_url
                local_file_to_save = ""
            else:
                file_url = uploaded_file.name
                local_file_to_save = uploaded_file
        else:
            raw_url = (request.data.get("file_url") or "").strip()
            if not raw_url.startswith(("http://", "https://")):
                return Response(
                    {"detail": "Прикрепите файл или фото документа перед загрузкой. / 请先拍照或选择单证文件后再上传，不可提交空文件。"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            file_url = raw_url
            file_hash = (request.data.get("file_hash") or hashlib.sha256(
                f"{order.id}:{doc_type.id}:{file_url}:{timezone.now().isoformat()}".encode()
            ).hexdigest())[:64]
            size_kb = max(1, int(request.data.get("size_kb") or 1))

        raw_expires = (request.data.get("expires_at") or "").strip()
        expires_at = None
        if raw_expires:
            from django.utils.dateparse import parse_date
            parsed = parse_date(raw_expires)
            if parsed is None:
                return Response(
                    {"detail": "到期日期格式须为 YYYY-MM-DD（例如 2027-01-15），或留空。/ Date must be YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            expires_at = parsed

        # Enforce single active document per (order, doc_type):
        # 1) Block re-upload once verified; 2) Replace existing uploaded/rejected record in-place.
        same_type_qs = Document.objects.filter(order=order, doc_type=doc_type).order_by("-uploaded_at")
        if same_type_qs.filter(status="verified").exists():
            return Response(
                {
                    "detail": (
                        f"Документ «{doc_type.name_ru}» по заказу {order.number} уже проверен и зафиксирован — повторная загрузка не требуется. / "
                        f"订单 {order.number} 的「{doc_type.name_cn or doc_type.name_ru}」已核验通过，无需重复上传。"
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        existing = same_type_qs.first()
        if existing:
            if local_file_to_save is not None:
                existing.file = local_file_to_save
            existing.file_url = file_url
            existing.file_hash = file_hash
            existing.size_kb = size_kb
            existing.status = "uploaded"
            existing.expires_at = expires_at
            existing.uploaded_by = request.user
            existing.uploaded_at = timezone.now()
            existing.verified_by = None
            existing.verified_at = None
            existing.save()
            if existing.file and not existing.file_url.startswith(("http://", "https://")):
                existing.file_url = existing.file.url
                existing.save(update_fields=["file_url"])
            same_type_qs.exclude(pk=existing.pk).delete()
            return Response(
                DocumentSerializer(existing, context={"request": request}).data,
                status=status.HTTP_200_OK,
            )

        doc = Document.objects.create(
            order=order,
            doc_type=doc_type,
            file=local_file_to_save if local_file_to_save else "",
            file_url=file_url,
            file_hash=file_hash,
            size_kb=size_kb,
            status="uploaded",
            expires_at=expires_at,
            uploaded_by=request.user,
        )
        if doc.file and not doc.file_url.startswith(("http://", "https://")):
            doc.file_url = doc.file.url
            doc.save(update_fields=["file_url"])

        return Response(
            DocumentSerializer(doc, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"])
    def completeness(self, request):
        """FR-023: Check document package completeness for an order and highlight missing required items."""
        scoped_orders = self._scoped_orders(request.user)
        order_id = request.query_params.get("order")
        order = scoped_orders.filter(id=order_id).first() if order_id else scoped_orders.order_by("-id").first()
        if not order:
            return Response({
                "order_id": None,
                "order_number": "",
                "required_count": 0,
                "uploaded_count": 0,
                "verified_count": 0,
                "missing_count": 0,
                "completion_pct": 0,
                "items": [],
            })

        all_types = list(DocumentType.objects.all().order_by("-is_required", "id"))
        order_docs = list(Document.objects.filter(order=order).select_related("doc_type").order_by("-uploaded_at"))
        latest_by_type = {}
        for d in order_docs:
            latest_by_type.setdefault(d.doc_type_id, d)

        items = []
        req_count = 0
        up_count = 0
        ver_count = 0
        missing_count = 0
        for dt in all_types:
            doc = latest_by_type.get(dt.id)
            st = doc.status if doc else "missing"
            if dt.is_required:
                req_count += 1
                if doc and st != "rejected":
                    up_count += 1
                else:
                    missing_count += 1
                if st == "verified":
                    ver_count += 1
            items.append({
                "doc_type_id": dt.id,
                "code": dt.code,
                "name_ru": dt.name_ru,
                "name_cn": dt.name_cn,
                "is_required": dt.is_required,
                "status": st,
                "document_id": doc.id if doc else None,
                "expires_at": doc.expires_at.isoformat() if (doc and doc.expires_at) else None,
            })

        pct = int(round((up_count / req_count) * 100)) if req_count > 0 else 100
        return Response({
            "order_id": order.id,
            "order_number": order.number,
            "required_count": req_count,
            "uploaded_count": up_count,
            "verified_count": ver_count,
            "missing_count": missing_count,
            "completion_pct": pct,
            "items": items,
        })

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        """FR-023: Customs broker verifies a document."""
        if getattr(request.user, "role_code", "") != "customs":
            return Response(
                {"detail": "Проверка и подтверждение документов доступны только таможенному представителю. / 仅报关代理可核验单证。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        doc = self.get_object()
        doc.status = "verified"
        doc.verified_by = request.user
        doc.verified_at = timezone.now()
        doc.save(update_fields=["status", "verified_by", "verified_at"])
        Document.objects.filter(order_id=doc.order_id, doc_type_id=doc.doc_type_id).exclude(pk=doc.pk).delete()
        return Response(DocumentSerializer(doc, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """FR-023: Customs broker rejects a document requiring re-upload."""
        if getattr(request.user, "role_code", "") != "customs":
            return Response(
                {"detail": "Отклонение документов доступно только таможенному представителю. / 仅报关代理可退回单证。"},
                status=status.HTTP_403_FORBIDDEN,
            )
        doc = self.get_object()
        doc.status = "rejected"
        doc.verified_by = request.user
        doc.verified_at = timezone.now()
        doc.save(update_fields=["status", "verified_by", "verified_at"])
        Document.objects.filter(order_id=doc.order_id, doc_type_id=doc.doc_type_id).exclude(pk=doc.pk).delete()
        return Response(DocumentSerializer(doc, context={"request": request}).data)

    @action(detail=False, methods=["post"])
    def scan_resolve(self, request):
        """FR-021: Resolve scanned barcode/QR to linked Order, Shipment, or Document, or bind batch barcode."""
        role = getattr(request.user, "role_code", "")
        if role not in self.SCAN_ALLOWED_ROLES:
            return Response(
                {"detail": "Сканирование штрих- и QR-кодов доступно поставщику, логисту и таможенному представителю. / 仅供应商、物流运营商和报关代理可执行扫码核验。"},
                status=status.HTTP_403_FORBIDDEN,
            )

        code = (request.data.get("code") or "").strip()
        if not code:
            return Response({"detail": "Empty barcode/QR code."}, status=status.HTTP_400_BAD_REQUEST)

        scoped_orders = self._scoped_orders(request.user)

        # 1. Check Document match (DOC:<id> or SHA-256 prefix)
        doc_match = None
        if code.upper().startswith("DOC:"):
            raw_id = code.split(":", 1)[1].strip()
            if raw_id.isdigit():
                doc_match = self.get_queryset().filter(id=int(raw_id)).first()
        elif len(code) >= 8:
            doc_match = self.get_queryset().filter(file_hash__istartswith=code).first()

        if doc_match:
            return Response({
                "matched_type": "document",
                "target_route": "documents",
                "target_id": doc_match.id,
                "order_id": doc_match.order_id,
                "order_number": doc_match.order.number,
                "title_zh": f"已匹配单证：{doc_match.doc_type.name_cn}（{doc_match.order.number}）",
                "title_ru": f"Найден документ: {doc_match.doc_type.name_ru} ({doc_match.order.number})",
                "title_en": f"Matched document: {doc_match.doc_type.code} ({doc_match.order.number})",
                "code": code,
            })

        # 2. Check Shipment match (tracking_no or number, within user's scoped orders)
        ship_match = Shipment.objects.filter(
            order__in=scoped_orders
        ).filter(
            Q(tracking_no__iexact=code) | Q(number__iexact=code)
        ).select_related("order").first()
        if ship_match:
            loc_label = f"QR/Barcode: {code}"
            recent_cutoff = timezone.now() - timedelta(minutes=10)
            already_logged = TrackingEvent.objects.filter(
                shipment=ship_match,
                status_code="SCANNED_CHECKPOINT",
                location=loc_label,
                event_at__gte=recent_cutoff,
            ).exists()
            if not already_logged:
                TrackingEvent.objects.create(
                    shipment=ship_match,
                    location=loc_label,
                    status_code="SCANNED_CHECKPOINT",
                    source="mobile_scanner",
                    created_by=request.user,
                    payload={"raw_code": code},
                )
            return Response({
                "matched_type": "shipment",
                "target_route": "tracking",
                "target_id": ship_match.id,
                "order_id": ship_match.order_id,
                "order_number": ship_match.order.number,
                "title_zh": f"已匹配运单：{ship_match.number}（已记录扫码节点）",
                "title_ru": f"Найдена перевозка: {ship_match.number} (отметка зафиксирована)",
                "title_en": f"Matched shipment: {ship_match.number} (checkpoint logged)",
                "code": code,
            })

        # 3. Check Order match (TR-2026-xxxx or ORDER:<id>)
        order_match = scoped_orders.filter(number__iexact=code).first()
        if not order_match and code.upper().startswith("ORDER:"):
            raw_id = code.split(":", 1)[1].strip()
            if raw_id.isdigit():
                order_match = scoped_orders.filter(id=int(raw_id)).first()
        if order_match:
            return Response({
                "matched_type": "order",
                "target_route": "order_detail",
                "target_id": order_match.id,
                "order_id": order_match.id,
                "order_number": order_match.number,
                "title_zh": f"已匹配订单：{order_match.number}",
                "title_ru": f"Найден заказ: {order_match.number}",
                "title_en": f"Matched order: {order_match.number}",
                "code": code,
            })

        # 4. Strict lookup: do NOT silently bind arbitrary unknown barcodes/QR codes
        return Response(
            {
                "detail": "Объект не найден в системе: отсканируйте существующий номер заказа, партии/трек-номера или документа (DOC:ID). / 未在系统中找到匹配的订单、运单或单证。"
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    @action(detail=False, methods=["post"], url_path="generate-pdf")
    def generate_pdf(self, request):
        """Enqueue N5 Celery async PDF trade document generation for a scoped Order."""
        order_id = request.data.get("order_id") or request.data.get("order")
        doc_type_code = (request.data.get("doc_type_code") or "INV").strip().upper()
        if not order_id:
            return Response({"detail": "order_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        order = self._scoped_orders(request.user).filter(pk=order_id).first()
        if order is None:
            return Response({"detail": "Order not found or not accessible."}, status=status.HTTP_404_NOT_FOUND)

        from sinorus_tradelite.celery import enqueue_task
        from .tasks import generate_order_pdf_document_async

        async_res = enqueue_task(
            generate_order_pdf_document_async,
            order.id,
            doc_type_code,
            request.user.id,
        )
        payload = async_res.result if hasattr(async_res, "result") and isinstance(async_res.result, dict) else {
            "status": "queued",
            "order_id": order.id,
            "doc_type": doc_type_code,
        }
        return Response(payload, status=status.HTTP_202_ACCEPTED)
