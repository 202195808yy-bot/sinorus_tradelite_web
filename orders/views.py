from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from core.permissions import RoleRequiredMixin
from .forms import IncidentForm
from .models import Incident, Order, OrderStage

STAGE_LABELS = {
    "RFQ_CONFIRMED": "1. Подтверждение RFQ / 询价确认",
    "PRODUCTION": "2. Производство / 生产制造",
    "PACKAGING": "3. Упаковка и маркировка / 打包贴标",
    "DISPATCHED": "4. Отгрузка и транзит / 发运在途",
    "CUSTOMS": "5. Таможенная очистка / 口岸清关",
    "DELIVERED": "6. Доставка получателю / 送达签收",
}

STAGE_TO_ORDER_STATUS = {
    "RFQ_CONFIRMED": Order.Status.IN_PROGRESS,
    "PRODUCTION": Order.Status.IN_PROGRESS,
    "PACKAGING": Order.Status.IN_PROGRESS,
    "DISPATCHED": Order.Status.SHIPPED,
    "CUSTOMS": Order.Status.CUSTOMS,
    "DELIVERED": Order.Status.DELIVERED,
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
    """P-11: Filterable registry of orders with fulfillment progress & open incidents count."""
    template_name = "orders/order_list.html"

    def get(self, request):
        status = request.GET.get("status", "").strip()
        q = request.GET.get("q", "").strip()
        qs = (
            Order.objects.select_related("buyer_company", "supplier_company")
            .annotate(
                total_stages=Count("stages", distinct=True),
                done_stages=Count("stages", filter=Q(stages__status=OrderStage.Status.COMPLETED), distinct=True),
                open_incidents=Count("incidents", filter=Q(incidents__status="open"), distinct=True),
            )
            .order_by("-created_at")
        )
        if status:
            qs = qs.filter(status=status)
        if q:
            qs = qs.filter(
                Q(number__icontains=q)
                | Q(buyer_company__name_ru__icontains=q)
                | Q(buyer_company__name_cn__icontains=q)
                | Q(supplier_company__name_ru__icontains=q)
                | Q(supplier_company__name_cn__icontains=q)
            )
        return render(
            request,
            self.template_name,
            {
                "orders": qs[:50],
                "status_choices": Order.Status.choices,
                "active_status": status,
                "q": q,
            },
        )


class OrderDetailView(LoginRequiredMixin, View):
    """P-12: Order detail card with 6 fulfillment stages, status sync, and linked tabs."""
    template_name = "orders/order_detail.html"

    def get(self, request, pk):
        order = get_object_or_404(
            Order.objects.select_related("buyer_company", "supplier_company", "request", "offer")
            .prefetch_related("stages__actor", "shipments", "documents", "payments", "incidents"),
            pk=pk,
        )
        stages = list(order.stages.all().order_by("planned_date", "id"))
        for st in stages:
            st.display_label = STAGE_LABELS.get(st.stage_code, st.stage_code)
        total_stages = len(stages)
        done_stages = sum(1 for st in stages if st.status == OrderStage.Status.COMPLETED)
        progress_pct = int((done_stages / total_stages) * 100) if total_stages else 0
        open_incidents_count = sum(1 for inc in order.incidents.all() if inc.status == "open")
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
            },
        )

    @transaction.atomic
    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        action = request.POST.get("action", "update_stage")

        if action == "complete_order":
            if request.user.role_code not in ("buyer", "admin"):
                raise PermissionDenied("Только покупатель или администратор может закрыть заказ.")
            if order.status != Order.Status.DELIVERED:
                messages.warning(request, "Завершить заказ можно после этапа доставки (DELIVERED). / 订单送达后方可确认结清。")
                return redirect("orders:detail", pk=order.pk)
            order.status = Order.Status.COMPLETED
            order.version = F("version") + 1
            order.save(update_fields=["status", "version", "updated_at"])
            messages.success(request, f"Заказ {order.number} успешно завершён. / 订单 {order.number} 已结清完成。")
            return redirect("orders:detail", pk=order.pk)

        stage_id = request.POST.get("stage_id")
        if not stage_id:
            return redirect("orders:detail", pk=order.pk)

        stage = get_object_or_404(OrderStage, pk=stage_id, order=order)
        allowed_stage_roles = ("supplier", "logistics", "customs", "admin")
        if request.user.role_code not in allowed_stage_roles:
            raise PermissionDenied("Недостаточно прав для обновления этапа заказа.")

        new_status = request.POST.get("stage_status", OrderStage.Status.COMPLETED)
        valid_statuses = {c[0] for c in OrderStage.Status.choices}
        if new_status not in valid_statuses:
            new_status = OrderStage.Status.COMPLETED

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
    """P-13: Register, review, and resolve order incidents."""
    allowed_roles = ("buyer", "supplier", "logistics", "customs", "admin")
    template_name = "orders/incident_form.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        incidents = order.incidents.select_related("reporter").order_by("-created_at")
        return render(
            request,
            self.template_name,
            {"order": order, "form": IncidentForm(), "incidents": incidents},
        )

    @transaction.atomic
    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        action = request.POST.get("action", "create")

        if action == "resolve":
            incident = get_object_or_404(Incident, pk=request.POST.get("incident_id"), order=order)
            if incident.status != "resolved":
                incident.status = "resolved"
                incident.resolved_at = timezone.now()
                incident.save(update_fields=["status", "resolved_at"])
                messages.success(request, f"Инцидент #{incident.pk} закрыт. / 异常 #{incident.pk} 已处理关闭。")
            return redirect("orders:incidents", pk=order.pk)

        form = IncidentForm(request.POST)
        if form.is_valid():
            inc = form.save(commit=False)
            inc.order = order
            inc.reporter = request.user
            inc.save()
            messages.warning(request, "Инцидент по заказу зарегистрирован. / 订单异常已登记。")
            return redirect("orders:incidents", pk=order.pk)

        incidents = order.incidents.select_related("reporter").order_by("-created_at")
        return render(request, self.template_name, {"order": order, "form": form, "incidents": incidents})
