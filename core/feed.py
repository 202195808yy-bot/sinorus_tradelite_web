from datetime import datetime, timedelta
from django.db.models import Q, Sum
from django.utils import timezone

from documents.models import Document
from finance.models import Payment
from logistics.models import TrackingEvent
from orders.models import Incident, OrderStage

COMMERCIAL_ROLES = ("buyer", "supplier", "finance", "admin")


def _actor_label(user_obj, fallback="System"):
    if not user_obj:
        return fallback
    return user_obj.full_name or user_obj.username


def compute_fm2_metrics(orders_qs, role_code: str):
    """FR-008: Pending payment amount (role-scoped), expiring docs (<=30d), and overdue tasks."""
    today = timezone.localdate()
    expiring_cutoff = today + timedelta(days=30)
    can_commercial = role_code in COMMERCIAL_ROLES

    docs_qs = Document.objects.filter(order__in=orders_qs).exclude(status="rejected")
    expiring_docs = docs_qs.filter(expires_at__isnull=False, expires_at__lte=expiring_cutoff).count()
    expired_docs = docs_qs.filter(expires_at__isnull=False, expires_at__lt=today).count()

    overdue_stages = OrderStage.objects.filter(
        order__in=orders_qs,
    ).filter(
        Q(status="delayed") | (Q(status__in=["pending", "in_progress"]) & Q(planned_date__lt=today))
    ).count()

    if can_commercial:
        pending_payments = (
            Payment.objects.filter(order__in=orders_qs, status=Payment.Status.PENDING)
            .aggregate(total=Sum("amount"))["total"]
            or 0
        )
    else:
        pending_payments = None

    return {
        "can_commercial": can_commercial,
        "pending_payments": pending_payments,
        "expiring_docs": expiring_docs,
        "overdue_tasks": expired_docs + overdue_stages,
        "expired_docs": expired_docs,
        "overdue_stages": overdue_stages,
    }


def build_deal_events(user, orders_qs, limit: int = 15):
    """FR-011: Chronological deal event stream with actor name and timestamp."""
    role = user.role_code
    can_commercial = role in COMMERCIAL_ROLES
    events = []

    # 1. Order stage updates
    for st in (
        OrderStage.objects.filter(order__in=orders_qs)
        .exclude(status="pending")
        .select_related("order", "actor")
        .order_by("-updated_at")[:limit]
    ):
        ts = st.updated_at
        actor = _actor_label(st.actor, "Система / 系统")
        events.append({
            "event_type": "stage",
            "order_id": st.order_id,
            "order_number": st.order.number,
            "title_zh": f"订单阶段 {st.stage_code} 更新为「{st.status}」",
            "title_ru": f"Этап {st.stage_code} заказа обновлён: {st.status}",
            "title_en": f"Stage {st.stage_code} updated to {st.status}",
            "actor_name": actor,
            "timestamp": ts.isoformat() if ts else "",
            "ts_dt": ts,
        })

    # 2. Customs documents uploaded / verified
    if role != "finance":
        for d in (
            Document.objects.filter(order__in=orders_qs)
            .select_related("order", "doc_type", "uploaded_by", "verified_by")
            .order_by("-uploaded_at")[:limit]
        ):
            is_verified = d.status == "verified" and d.verified_at
            ts = d.verified_at if is_verified else d.uploaded_at
            actor = _actor_label(d.verified_by if is_verified else d.uploaded_by, "Система / 系统")
            cn_name = d.doc_type.name_cn or d.doc_type.code
            ru_name = d.doc_type.name_ru or d.doc_type.code
            events.append({
                "event_type": "document",
                "order_id": d.order_id,
                "order_number": d.order.number,
                "title_zh": f"单证「{cn_name}」{'核验通过' if is_verified else '已上传'}",
                "title_ru": f"Документ «{ru_name}» {'проверен' if is_verified else 'загружен'}",
                "title_en": f"Document {d.doc_type.code} {'verified' if is_verified else 'uploaded'}",
                "actor_name": actor,
                "timestamp": ts.isoformat() if ts else "",
                "ts_dt": ts,
            })

    # 3. Logistics tracking events
    if role != "finance":
        for ev in (
            TrackingEvent.objects.filter(shipment__order__in=orders_qs)
            .select_related("shipment", "shipment__order", "created_by")
            .order_by("-event_at")[:limit]
        ):
            ts = ev.event_at
            actor = _actor_label(ev.created_by, "Логист / 物流专员")
            loc = ev.location or "—"
            events.append({
                "event_type": "tracking",
                "order_id": ev.shipment.order_id,
                "order_number": ev.shipment.order.number,
                "title_zh": f"口岸轨迹更新：{loc}（{ev.status_code}）",
                "title_ru": f"Трекинг: {loc} ({ev.status_code})",
                "title_en": f"Tracking update: {loc} ({ev.status_code})",
                "actor_name": actor,
                "timestamp": ts.isoformat() if ts else "",
                "ts_dt": ts,
            })

    # 4. Payments (commercial roles only)
    if can_commercial:
        for p in (
            Payment.objects.filter(order__in=orders_qs)
            .select_related("order", "confirmed_by")
            .order_by("-updated_at")[:limit]
        ):
            ts = p.paid_at or p.updated_at
            actor = _actor_label(p.confirmed_by, "Финансы / 财务")
            events.append({
                "event_type": "payment",
                "order_id": p.order_id,
                "order_number": p.order.number,
                "title_zh": f"结算单 {p.number}（{p.amount} {p.currency}）状态：{p.status}",
                "title_ru": f"Платёж {p.number} ({p.amount} {p.currency}): {p.status}",
                "title_en": f"Payment {p.number} ({p.amount} {p.currency}): {p.status}",
                "actor_name": actor,
                "timestamp": ts.isoformat() if ts else "",
                "ts_dt": ts,
            })

    # 5. Incidents
    for inc in (
        Incident.objects.filter(order__in=orders_qs)
        .select_related("order", "reporter")
        .order_by("-created_at")[:limit]
    ):
        ts = inc.created_at
        actor = _actor_label(inc.reporter, "Участник / 参与方")
        events.append({
            "event_type": "incident",
            "order_id": inc.order_id,
            "order_number": inc.order.number,
            "title_zh": f"异常事件（{inc.incident_type}）：{inc.description[:40]}",
            "title_ru": f"Инцидент ({inc.incident_type}): {inc.description[:40]}",
            "title_en": f"Incident ({inc.incident_type}): {inc.description[:40]}",
            "actor_name": actor,
            "timestamp": ts.isoformat() if ts else "",
            "ts_dt": ts,
        })

    min_dt = timezone.make_aware(datetime(1970, 1, 1)) if timezone.is_aware(timezone.now()) else datetime(1970, 1, 1)
    events.sort(key=lambda e: e["ts_dt"] or min_dt, reverse=True)
    return events[:limit]
