import csv
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from accounts.models import User
from comms.models import Notification
from core.permissions import RoleRequiredMixin
from core.views import COMMERCIAL_ROLES, _scoped_orders
from .forms import IncidentForm
from .models import Incident, Order, OrderStage

STAGE_LABELS = {
    "RFQ_CONFIRMED": "1. Подтверждение RFQ / 询价确认",
    "PRODUCTION": "2. Производство / 生产制造",
    "PACKAGING": "3. Упаковка и маркировка / 打包贴标",
    "DISPATCHED": "4. Отгрузка и транзит / 发运在途",
    "CUSTOMS": "5. Таможенная очистка / 口岸清关",
    "DELIVERED": "6. Доставка получателю / 送达签收",
    "SETTLED": "7. Расчёты и закрытие / 财务结算与归档",
}

STAGE_TO_ORDER_STATUS = {
    "RFQ_CONFIRMED": Order.Status.IN_PROGRESS,
    "PRODUCTION": Order.Status.IN_PROGRESS,
    "PACKAGING": Order.Status.IN_PROGRESS,
    "DISPATCHED": Order.Status.SHIPPED,
    "CUSTOMS": Order.Status.CUSTOMS,
    "DELIVERED": Order.Status.DELIVERED,
    "SETTLED": Order.Status.COMPLETED,
}

ORDER_STATUS_RANK = {
    Order.Status.CREATED: 0,
    Order.Status.IN_PROGRESS: 1,
    Order.Status.SHIPPED: 2,
    Order.Status.CUSTOMS: 3,
    Order.Status.DELIVERED: 4,
    Order.Status.COMPLETED: 5,
}


def _sync_order_status_from_stages(order: Order) -> None:
    """Advance order.status based on completed stages without downgrading terminal states."""
    if order.status in (Order.Status.COMPLETED, Order.Status.CANCELLED):
        return
    completed_codes = list(
        order.stages.filter(status=OrderStage.Status.COMPLETED).values_list("stage_code", flat=True)
    )
    if not completed_codes:
        return
    best_status = order.status
    best_rank = ORDER_STATUS_RANK.get(best_status, 0)
    for code in completed_codes:
        mapped = STAGE_TO_ORDER_STATUS.get(code)
        if mapped and ORDER_STATUS_RANK.get(mapped, 0) > best_rank:
            best_status = mapped
            best_rank = ORDER_STATUS_RANK[mapped]
    if best_status != order.status:
        order.status = best_status
        order.version = F("version") + 1
        order.save(update_fields=["status", "version", "updated_at"])
        order.refresh_from_db()


class OrderListView(LoginRequiredMixin, View):
    """P-11: Company-scoped, filterable, paginated registry of orders with CSV export."""
    template_name = "orders/order_list.html"

    def _export_csv(self, orders, can_commercial: bool):
        resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
        resp["Content-Disposition"] = 'attachment; filename="orders_registry.csv"'
        writer = csv.writer(resp)
        headers = ["Order Number", "Buyer", "Supplier", "Status", "Stages Done", "Open Incidents"]
        if can_commercial:
            headers.insert(3, "Amount")
            headers.insert(4, "Currency")
        writer.writerow(headers)
        for o in orders:
            row = [
                o.number,
                o.buyer_company.name_ru,
                o.supplier_company.name_ru,
                o.status,
                f"{o.done_stages}/{o.total_stages}",
                o.open_incidents,
            ]
            if can_commercial:
                row.insert(3, o.total_amount)
                row.insert(4, o.currency)
            writer.writerow(row)
        return resp

    def get(self, request):
        status = request.GET.get("status", "").strip()
        q = request.GET.get("q", "").strip()
        company_id = request.GET.get("company", "").strip()
        date_from = request.GET.get("date_from", "").strip()
        date_to = request.GET.get("date_to", "").strip()
        can_commercial = request.user.role_code in COMMERCIAL_ROLES

        qs = (
            _scoped_orders(request.user)
            .select_related("buyer_company", "supplier_company")
            .annotate(
                total_stages=Count("stages", distinct=True),
                done_stages=Count("stages", filter=Q(stages__status=OrderStage.Status.COMPLETED), distinct=True),
                open_incidents=Count("incidents", filter=Q(incidents__status="open"), distinct=True),
            )
            .order_by("-created_at")
        )
        cp_map = {}
        for o in qs.only("buyer_company_id", "supplier_company_id", "buyer_company__name_ru", "buyer_company__name_cn", "supplier_company__name_ru", "supplier_company__name_cn"):
            cp_map[o.buyer_company_id] = (o.buyer_company.name_ru, o.buyer_company.name_cn)
            cp_map[o.supplier_company_id] = (o.supplier_company.name_ru, o.supplier_company.name_cn)
        counterparties = [
            {"id": cid, "name_ru": names[0], "name_cn": names[1]}
            for cid, names in sorted(cp_map.items(), key=lambda x: x[1][0])
        ]

        if status:
            qs = qs.filter(status=status)
        if company_id.isdigit():
            cid = int(company_id)
            qs = qs.filter(Q(buyer_company_id=cid) | Q(supplier_company_id=cid))
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        if q:
            qs = qs.filter(
                Q(number__icontains=q)
                | Q(buyer_company__name_ru__icontains=q)
                | Q(buyer_company__name_cn__icontains=q)
                | Q(supplier_company__name_ru__icontains=q)
                | Q(supplier_company__name_cn__icontains=q)
            )

        if request.GET.get("export") == "csv":
            return self._export_csv(qs[:500], can_commercial)

        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))

        return render(
            request,
            self.template_name,
            {
                "orders": page_obj,
                "page_obj": page_obj,
                "total_orders": paginator.count,
                "can_commercial": can_commercial,
                "status_choices": Order.Status.choices,
                "counterparties": counterparties,
                "active_status": status,
                "active_company": company_id,
                "date_from": date_from,
                "date_to": date_to,
                "q": q,
            },
        )


STAGE_ALLOWED_ROLES = {
    "RFQ_CONFIRMED": ("supplier",),
    "PRODUCTION": ("supplier",),
    "PACKAGING": ("supplier",),
    "DISPATCHED": ("supplier", "logistics"),
    "CUSTOMS": ("customs",),
    "DELIVERED": ("logistics",),
    "SETTLED": ("finance", "buyer"),
}


class OrderDetailView(LoginRequiredMixin, View):
    """P-12: Order detail card with 7 fulfillment stages, status sync, and linked tabs."""
    template_name = "orders/order_detail.html"

    def get(self, request, pk):
        order = get_object_or_404(
            _scoped_orders(request.user)
            .select_related("buyer_company", "supplier_company", "request", "offer")
            .prefetch_related("stages__actor", "shipments", "documents", "payments", "incidents"),
            pk=pk,
        )
        stages = list(order.stages.all().order_by("planned_date", "id"))
        role = request.user.role_code
        is_order_open = order.status not in (Order.Status.COMPLETED, Order.Status.CANCELLED)
        prev_all_done = True
        for st in stages:
            st.display_label = STAGE_LABELS.get(st.stage_code, st.stage_code)
            st.can_update = (
                is_order_open
                and prev_all_done
                and st.status != OrderStage.Status.COMPLETED
                and role in STAGE_ALLOWED_ROLES.get(st.stage_code, ())
            )
            if st.status != OrderStage.Status.COMPLETED:
                prev_all_done = False
        total_stages = len(stages)
        done_stages = sum(1 for st in stages if st.status == OrderStage.Status.COMPLETED)
        progress_pct = int((done_stages / total_stages) * 100) if total_stages else 0
        open_incidents_count = sum(1 for inc in order.incidents.all() if inc.status == "open")
        can_complete_order = (
            order.status == Order.Status.DELIVERED
            and role == "buyer"
            and order.buyer_company_id == request.user.company_id
        )
        return render(
            request,
            self.template_name,
            {
                "order": order,
                "stages": stages,
                "total_stages": total_stages,
                "done_stages": done_stages,
                "progress_pct": progress_pct,
                "open_incidents_count": open_incidents_count,
                "can_commercial": role in COMMERCIAL_ROLES,
                "can_complete_order": can_complete_order,
            },
        )

    @transaction.atomic
    def post(self, request, pk):
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        action = request.POST.get("action", "update_stage")

        if action == "complete_order":
            if request.user.role_code != "buyer" or order.buyer_company_id != request.user.company_id:
                raise PermissionDenied("Подтвердить завершение заказа может только компания-покупатель.")
            if order.status != Order.Status.DELIVERED:
                messages.warning(request, "Завершить заказ можно после этапа доставки (DELIVERED). / 订单送达后方可确认结清。")
                return redirect("orders:detail", pk=order.pk)
            order.status = Order.Status.COMPLETED
            order.version = F("version") + 1
            order.save(update_fields=["status", "version", "updated_at"])
            messages.success(request, f"Заказ {order.number} успешно завершён. / 订单 {order.number} 已结清完成。")
            return redirect("orders:detail", pk=order.pk)

        if order.status in (Order.Status.COMPLETED, Order.Status.CANCELLED):
            messages.warning(request, "Завершённый или отменённый заказ заблокирован для изменения этапов. / 已结清或已取消的订单不可再修改履约阶段。")
            return redirect("orders:detail", pk=order.pk)

        stage_id = request.POST.get("stage_id")
        if not stage_id:
            return redirect("orders:detail", pk=order.pk)

        stage = get_object_or_404(OrderStage, pk=stage_id, order=order)
        allowed_for_stage = STAGE_ALLOWED_ROLES.get(stage.stage_code, ())
        if request.user.role_code not in allowed_for_stage:
            raise PermissionDenied("Недостаточно прав для обновления этого этапа заказа.")

        new_status = request.POST.get("stage_status", OrderStage.Status.COMPLETED)
        valid_statuses = {c[0] for c in OrderStage.Status.choices}
        if new_status not in valid_statuses:
            new_status = OrderStage.Status.COMPLETED

        if new_status == OrderStage.Status.COMPLETED:
            ordered_stages = list(order.stages.all().order_by("planned_date", "id"))
            for prev in ordered_stages:
                if prev.pk == stage.pk:
                    break
                if prev.status != OrderStage.Status.COMPLETED:
                    messages.warning(
                        request,
                        f"Сначала завершите предыдущий этап ({prev.stage_code}). / 请先完成前置阶段（{prev.stage_code}），不可越级操作。",
                    )
                    return redirect("orders:detail", pk=order.pk)

        # Dispatch guard: require at least one shipment batch before completing DISPATCHED
        if stage.stage_code == "DISPATCHED" and new_status == OrderStage.Status.COMPLETED:
            if not order.shipments.exists():
                messages.warning(
                    request,
                    "Нельзя завершить этап отгрузки: сначала зарегистрируйте партию отгрузки. / "
                    "无法完成批次发运：请先录入至少一条发运批次记录。",
                )
                return redirect("orders:detail", pk=order.pk)

        # Customs clearance guard: require all mandatory document types to be verified before completing CUSTOMS
        if stage.stage_code == "CUSTOMS" and new_status == OrderStage.Status.COMPLETED:
            from documents.models import Document, DocumentType

            required_types = list(DocumentType.objects.filter(is_required=True).order_by("code"))
            verified_type_ids = set(
                Document.objects.filter(order=order, status="verified").values_list("doc_type_id", flat=True)
            )
            missing_dts = [dt for dt in required_types if dt.id not in verified_type_ids]
            if missing_dts:
                ru_str = ", ".join(dt.name_ru or dt.code for dt in missing_dts)
                cn_str = "、".join(dt.name_cn or dt.code for dt in missing_dts)
                messages.warning(
                    request,
                    f"Нельзя завершить этап таможенной очистки: не проверены обязательные документы ({ru_str}). / "
                    f"无法完成口岸清关：以下必填报关单证尚未核验通过（{cn_str}），请先在单证清单中补齐并核验。",
                )
                return redirect("orders:detail", pk=order.pk)

        # Settlement guard: require at least one confirmed payment before completing SETTLED
        if stage.stage_code == "SETTLED" and new_status == OrderStage.Status.COMPLETED:
            if not order.payments.filter(status="confirmed").exists():
                messages.warning(
                    request,
                    "Нельзя завершить расчёт: сначала подтвердите оплату в разделе «Финансы». / "
                    "无法完成财务结算与归档：请先由财务在「财务结算」中核销确认该订单款项。",
                )
                return redirect("orders:detail", pk=order.pk)

        stage.status = new_status
        if new_status == OrderStage.Status.COMPLETED:
            stage.actual_date = timezone.localdate()
        stage.actor = request.user
        stage.version = F("version") + 1
        stage.save()
        stage.refresh_from_db()

        _sync_order_status_from_stages(order)
        messages.success(
            request,
            f"Этап {stage.stage_code} обновлён: {stage.get_status_display()}. / 阶段 {stage.stage_code} 状态已更新。",
        )
        return redirect("orders:detail", pk=order.pk)


class IncidentView(RoleRequiredMixin, View):
    """P-13: Register, review, and resolve order incidents with automatic party notification."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "orders/incident_form.html"

    def get(self, request, pk):
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        incidents = order.incidents.select_related("reporter").order_by("-created_at")
        return render(
            request,
            self.template_name,
            {"order": order, "form": IncidentForm(), "incidents": incidents},
        )

    @transaction.atomic
    def post(self, request, pk):
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        action = request.POST.get("action", "create")

        if action == "resolve":
            incident = get_object_or_404(Incident.objects.select_related("reporter"), pk=request.POST.get("incident_id"), order=order)
            if incident.status != "resolved":
                incident.status = "resolved"
                incident.resolved_at = timezone.now()
                incident.save(update_fields=["status", "resolved_at"])
                if incident.reporter_id and incident.reporter_id != request.user.pk:
                    Notification.objects.create(
                        user=incident.reporter,
                        order=order,
                        ntype="incident",
                        title=f"Инцидент #{incident.pk} по заказу {order.number} закрыт / 订单 {order.number} 异常 #{incident.pk} 已处理关闭",
                        body=f"[{incident.incident_type}] {incident.description[:140]}",
                    )
                messages.success(request, f"Инцидент #{incident.pk} закрыт. / 异常 #{incident.pk} 已处理关闭。")
            return redirect("orders:incidents", pk=order.pk)

        form = IncidentForm(request.POST)
        if form.is_valid():
            inc = form.save(commit=False)
            inc.order = order
            inc.reporter = request.user
            inc.save()

            recipients = {u for u in (order.buyer, order.supplier) if u and u.pk != request.user.pk}
            carrier_ids = list(order.shipments.values_list("carrier_id", flat=True).distinct())
            if carrier_ids:
                logistics_users = User.objects.filter(
                    role__code="logistics", is_active=True, company_id__in=carrier_ids
                )
            else:
                logistics_users = User.objects.filter(role__code="logistics", is_active=True)
            customs_users = User.objects.filter(role__code="customs", is_active=True)
            for u in list(logistics_users) + list(customs_users):
                if u.pk != request.user.pk:
                    recipients.add(u)

            Notification.objects.bulk_create(
                [
                    Notification(
                        user=recipient,
                        order=order,
                        ntype="incident",
                        title=f"Инцидент по заказу {order.number} / 订单异常预警",
                        body=f"[{inc.incident_type}] {inc.description[:140]}",
                    )
                    for recipient in recipients
                ]
            )

            messages.warning(request, "Инцидент по заказу зарегистрирован. / 订单异常已登记。")
            return redirect("orders:incidents", pk=order.pk)

        incidents = order.incidents.select_related("reporter").order_by("-created_at")
        return render(request, self.template_name, {"order": order, "form": form, "incidents": incidents})
