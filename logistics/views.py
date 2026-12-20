from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from comms.models import Notification
from core.permissions import RoleRequiredMixin
from core.views import _scoped_orders
from orders.models import OrderStage
from orders.views import _sync_order_status_from_stages
from .forms import ShipmentCreateForm, TrackingEventForm
from .models import Shipment

TRACKING_TO_STAGE_CODE = {
    "DISPATCHED": "DISPATCHED",
    "CUSTOMS": "CUSTOMS",
    "CUSTOMS_CLEARED": "CUSTOMS",
    "DELIVERED": "DELIVERED",
}


def _next_shipment_number() -> str:
    year = timezone.now().year
    seq = Shipment.objects.count() + 901
    while True:
        candidate = f"PL-{year}-{seq:04d}"
        if not Shipment.objects.filter(number=candidate).exists():
            return candidate
        seq += 1


class ShipmentListView(RoleRequiredMixin, View):
    """P-14: Company-scoped, paginated registry of shipments and border crossings."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "logistics/shipment_list.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        status = request.GET.get("status", "").strip()
        scoped_orders = _scoped_orders(request.user)
        qs = Shipment.objects.filter(order__in=scoped_orders).select_related("order", "carrier").order_by("-updated_at")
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
        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))
        return render(
            request,
            self.template_name,
            {
                "shipments": page_obj,
                "page_obj": page_obj,
                "total_shipments": paginator.count,
                "q": q,
                "active_status": status,
            },
        )


class ShipmentCreateView(RoleRequiredMixin, View):
    """Create a new cross-border shipment batch for an order (Supplier / Logistics only)."""
    allowed_roles = ("supplier", "logistics")
    template_name = "logistics/shipment_form.html"

    def get(self, request):
        initial = {}
        order_id = request.GET.get("order")
        if order_id:
            initial["order"] = order_id
        form = ShipmentCreateForm(initial=initial)
        form.fields["order"].queryset = _scoped_orders(request.user).exclude(status="cancelled")
        return render(request, self.template_name, {"form": form})

    def post(self, request):
        form = ShipmentCreateForm(request.POST)
        form.fields["order"].queryset = _scoped_orders(request.user).exclude(status="cancelled")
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
    """P-15: Shipment detail, route tracking timeline, and automatic OrderStage sync."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "logistics/shipment_detail.html"

    def get(self, request, pk):
        import re

        shipment = get_object_or_404(
            Shipment.objects.filter(order__in=_scoped_orders(request.user)).select_related("order", "carrier"),
            pk=pk,
        )
        lang = getattr(request, "LANGUAGE_CODE", "ru") or "ru"
        is_zh = lang.startswith("zh")
        is_en = lang.startswith("en")

        status_labels = {
            "PREPARED": ("备货待发", "Подготовлена", "Prepared", "bg-secondary-subtle text-dark", "#64748b"),
            "DISPATCHED": ("已发运", "Отгружена", "Dispatched", "bg-primary-subtle text-primary", "#2563eb"),
            "DEPARTED": ("已发运", "Отправлена", "Departed", "bg-primary-subtle text-primary", "#2563eb"),
            "IN_TRANSIT": ("在途中", "В пути", "In Transit", "bg-primary-subtle text-primary", "#2563eb"),
            "CUSTOMS": ("口岸报关", "Таможня", "Customs", "bg-warning-subtle text-dark", "#d97706"),
            "RELEASED": ("已放行", "Выпущена", "Released", "bg-success-subtle text-success", "#16a34a"),
            "DELIVERED": ("已签收", "Доставлена", "Delivered", "bg-success text-white", "#16a34a"),
            "SCANNED_CHECKPOINT": ("扫码核验", "Сканирование", "Scan Verified", "bg-info-subtle text-primary", "#0284c7"),
        }
        source_labels = {
            "web": ("Web 工作台", "Веб-кабинет", "Web"),
            "mobile": ("移动端", "Мобильное прил.", "Mobile"),
            "mobile_scanner": ("移动端扫码", "Мобильный сканер", "Mobile Scanner"),
        }

        raw_events = list(shipment.events.select_related("created_by").order_by("-event_at"))
        display_events = []
        seen_keys = {}
        for ev in raw_events:
            minute_key = ev.event_at.strftime("%Y-%m-%d %H:%M") if ev.event_at else ""
            dedupe_key = (ev.status_code, (ev.location or "").strip(), minute_key)
            if dedupe_key in seen_keys:
                seen_keys[dedupe_key]["repeat_count"] += 1
                continue

            code_upper = (ev.status_code or "").upper()
            st_meta = status_labels.get(code_upper)
            if st_meta:
                st_label = st_meta[0] if is_zh else (st_meta[2] if is_en else st_meta[1])
                badge_cls, dot_color = st_meta[3], st_meta[4]
            else:
                st_label, badge_cls, dot_color = ev.status_code, "bg-secondary-subtle text-dark", "#64748b"

            raw_loc = (ev.location or "").strip()
            raw_code_hint = ""
            if raw_loc.startswith(("EAN/QR:", "QR/Barcode:")):
                payload_str = raw_loc.split(":", 1)[1].strip()
                fiscal_m = re.search(r"s=([0-9]+(?:\.[0-9]+)?)", payload_str) if ("fn=" in payload_str and "s=" in payload_str) else None
                if fiscal_m:
                    amt = fiscal_m.group(1)
                    title = (
                        f"移动端扫码登记票据凭证（金额 {amt}）" if is_zh
                        else (f"Receipt QR logged (amount {amt})" if is_en else f"Сканирование чека по QR ({amt})")
                    )
                else:
                    title = (
                        f"移动端扫码节点核验（{shipment.number}）" if is_zh
                        else (f"Mobile barcode checkpoint ({shipment.number})" if is_en else f"Сканирование контрольной точки ({shipment.number})")
                    )
                raw_code_hint = payload_str if len(payload_str) <= 44 else f"{payload_str[:24]}…{payload_str[-12:]}"
            elif " / " in raw_loc:
                parts = [p.strip() for p in raw_loc.split(" / ", 1)]
                title = parts[1] if is_zh else parts[0]
            else:
                title = raw_loc or st_label

            if not raw_code_hint and isinstance(ev.payload, dict) and ev.payload.get("raw_code"):
                rc = str(ev.payload["raw_code"])
                raw_code_hint = rc if len(rc) <= 44 else f"{rc[:24]}…{rc[-12:]}"

            src_tuple = source_labels.get((ev.source or "").lower())
            src_label = (src_tuple[0] if is_zh else (src_tuple[2] if is_en else src_tuple[1])) if src_tuple else (ev.source or "")

            item = {
                "event": ev,
                "status_label": st_label,
                "badge_class": badge_cls,
                "dot_color": dot_color,
                "title": title,
                "raw_code_hint": raw_code_hint,
                "source_label": src_label,
                "repeat_count": 1,
            }
            seen_keys[dedupe_key] = item
            display_events.append(item)

        ship_st = status_labels.get((shipment.status or "").upper())
        shipment_status_label = (
            (ship_st[0] if is_zh else (ship_st[2] if is_en else ship_st[1])) if ship_st else shipment.status
        )
        can_add_event = request.user.role_code in ("supplier", "logistics", "customs") and shipment.status != "delivered"

        return render(
            request,
            self.template_name,
            {
                "shipment": shipment,
                "shipment_status_label": shipment_status_label,
                "events": display_events,
                "can_add_event": can_add_event,
                "form": TrackingEventForm(),
            },
        )

    @transaction.atomic
    def post(self, request, pk):
        shipment = get_object_or_404(
            Shipment.objects.filter(order__in=_scoped_orders(request.user)).select_related("order", "order__buyer"),
            pk=pk,
        )
        if request.user.role_code not in ("supplier", "logistics", "customs"):
            raise PermissionDenied("Обновлять трекинг могут только логистический оператор, поставщик или таможенный представитель.")
        if shipment.status == "delivered":
            messages.warning(request, "Отгрузка уже доставлена и закрыта для новых событий. / 该运单已签收完成，不可再回退或追加轨迹。")
            return redirect("logistics:detail", pk=shipment.pk)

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

            # Auto-sync corresponding OrderStage & Order.status
            mapped_stage = TRACKING_TO_STAGE_CODE.get(ev.status_code)
            if mapped_stage:
                stage = OrderStage.objects.filter(order=shipment.order, stage_code=mapped_stage).first()
                if stage and stage.status != OrderStage.Status.COMPLETED:
                    stage.status = OrderStage.Status.COMPLETED
                    stage.actual_date = timezone.localdate()
                    stage.actor = request.user
                    stage.version = F("version") + 1
                    stage.save(update_fields=["status", "actual_date", "actor", "version", "updated_at"])
                _sync_order_status_from_stages(shipment.order)

            # Notify buyer on milestone update
            if shipment.order.buyer_id and shipment.order.buyer_id != request.user.pk:
                Notification.objects.create(
                    user=shipment.order.buyer,
                    order=shipment.order,
                    ntype="shipment",
                    title=f"Отгрузка {shipment.number}: {ev.status_code} / 物流节点更新",
                    body=f"Локация / 位置: {ev.location}",
                )

            messages.success(request, "Событие трекинга добавлено. / 物流轨迹节点已更新。")
            return redirect("logistics:detail", pk=shipment.pk)

        events = shipment.events.select_related("created_by").order_by("-event_at")
        return render(request, self.template_name, {"shipment": shipment, "events": events, "form": form})
