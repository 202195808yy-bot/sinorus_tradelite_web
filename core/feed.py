from datetime import datetime, timedelta
from django.db.models import Q, Sum
from django.utils import timezone

from documents.models import Document
from finance.models import Payment
from logistics.models import TrackingEvent
from orders.models import Incident, OrderStage
from procurement.models import Request

COMMERCIAL_ROLES = ("buyer", "supplier", "finance", "admin")

# (zh, ru, en) labels so the event feed never leaks raw ORM codes to end users.
STAGE_LABELS = {
    "RFQ_CONFIRMED": ("询价确认", "Подтверждение RFQ", "RFQ confirmed"),
    "PRODUCTION": ("排产生产", "Производство", "Production"),
    "PACKAGING": ("包装备货", "Упаковка", "Packaging"),
    "DISPATCHED": ("发运出库", "Отгрузка", "Dispatched"),
    "CUSTOMS": ("口岸清关", "Таможенное оформление", "Customs clearance"),
    "DELIVERED": ("交付签收", "Доставка", "Delivered"),
    "SETTLED": ("结算完结", "Расчёты завершены", "Settled"),
}
STAGE_STATUS_LABELS = {
    "pending": ("待执行", "Ожидает", "pending"),
    "in_progress": ("进行中", "Выполняется", "in progress"),
    "completed": ("已完成", "Выполнен", "completed"),
    "delayed": ("延误", "Задержка", "delayed"),
    "incident": ("异常", "Инцидент", "incident"),
}
PAYMENT_STATUS_LABELS = {
    "pending": ("待付款", "Ожидает оплаты", "pending"),
    "submitted": ("已提交待核销", "Оплата отправлена", "payment submitted"),
    "partial": ("部分到账", "Частично оплачен", "partial"),
    "confirmed": ("已确认", "Подтверждён", "confirmed"),
    "disputed": ("争议", "Спор", "disputed"),
    "cancelled": ("已取消", "Отменён", "cancelled"),
}
INCIDENT_TYPE_LABELS = {
    "delay": ("运输延误", "Задержка", "Delay"),
    "damage": ("货损", "Повреждение груза", "Damage"),
    "customs_hold": ("海关扣留", "Задержка на таможне", "Customs hold"),
    "documents": ("单证问题", "Проблема с документами", "Document issue"),
    "packaging_check": ("包装核查", "Проверка упаковки", "Packaging check"),
    "other": ("其他异常", "Прочее", "Other"),
}
TRACKING_STATUS_LABELS = {
    "BORDER_CLEARED": ("已通关放行", "Граница пройдена", "Border cleared"),
    "BORDER_ARRIVED": ("已抵达口岸", "Прибыл на границу", "Arrived at border"),
    "IN_TRANSIT": ("运输途中", "В пути", "In transit"),
    "DEPARTED": ("已发车", "Отправлен", "Departed"),
    "DELIVERED": ("已送达", "Доставлен", "Delivered"),
    "SCANNED_CHECKPOINT": ("扫码核验", "Сканирование", "Scanned"),
}


def _lbl(table, code, fallback=None):
    """Return (zh, ru, en) tuple for `code`, falling back to the raw code."""
    raw = fallback if fallback is not None else code
    return table.get(code) or (raw, raw, raw)


def _actor_label(user_obj, fallback="System"):
    if not user_obj:
        return fallback
    return user_obj.full_name or user_obj.username


def _split_bilingual(text: str):
    """Split 'RU / ZH' bilingual strings into (zh, ru) parts."""
    raw = (text or "").strip()
    if not raw:
        return "—", "—"
    if " / " in raw:
        left, right = [p.strip() for p in raw.split(" / ", 1)]
        has_cjk_left = any("\u4e00" <= ch <= "\u9fff" for ch in left)
        has_cjk_right = any("\u4e00" <= ch <= "\u9fff" for ch in right)
        if has_cjk_right and not has_cjk_left:
            return right, left
        if has_cjk_left and not has_cjk_right:
            return left, right
        return right, left
    return raw, raw


def _truncate_clean(text: str, max_len: int = 80) -> str:
    """Truncate text cleanly at a word boundary with ellipsis."""
    raw = " ".join((text or "").split())
    if len(raw) <= max_len:
        return raw
    cut = raw[:max_len].rstrip()
    if " " in cut and len(cut.rsplit(" ", 1)[0]) >= max_len // 2:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(".,;:!?-") + "…"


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

    # 0. Procurement RFQs (newly created / open requests)
    if role in ("buyer", "supplier", "admin"):
        rfqs_qs = Request.objects.select_related("buyer", "company")
        if role == "buyer":
            rfqs_qs = rfqs_qs.filter(company_id=user.company_id) if user.company_id else rfqs_qs.none()
        for req in rfqs_qs.order_by("-created_at")[:limit]:
            ts = req.created_at
            actor = _actor_label(req.buyer, "Покупатель / 采购商")
            title_short = _truncate_clean(req.title, 48)
            title_trans = _truncate_clean(req.title_translated or req.title, 48)
            events.append({
                "event_type": "rfq",
                "order_id": req.id,
                "order_number": req.number,
                "title_zh": f"发起询价单「{title_short}」",
                "title_ru": f"Создан запрос цены «{title_trans}»",
                "title_en": f"RFQ created: {title_short}",
                "actor_name": actor,
                "timestamp": ts.isoformat() if ts else "",
                "ts_dt": ts,
            })

    # 1. Order stage updates
    for st in (
        OrderStage.objects.filter(order__in=orders_qs)
        .exclude(status="pending")
        .select_related("order", "actor")
        .order_by("-updated_at")[:limit]
    ):
        ts = st.updated_at
        actor = _actor_label(st.actor, "Система / 系统")
        s_zh, s_ru, s_en = _lbl(STAGE_LABELS, st.stage_code)
        t_zh, t_ru, t_en = _lbl(STAGE_STATUS_LABELS, st.status)
        events.append({
            "event_type": "stage",
            "order_id": st.order_id,
            "order_number": st.order.number,
            "title_zh": f"订单阶段「{s_zh}」{t_zh}",
            "title_ru": f"Этап «{s_ru}»: {t_ru}",
            "title_en": f"Stage \"{s_en}\": {t_en}",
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
        seen_tracking_keys = set()
        for ev in (
            TrackingEvent.objects.filter(shipment__order__in=orders_qs)
            .select_related("shipment", "shipment__order", "created_by")
            .order_by("-event_at")[: limit * 2]
        ):
            ts = ev.event_at
            minute_key = ts.strftime("%Y-%m-%d %H:%M") if ts else ""
            dedup_key = (ev.shipment_id, ev.status_code, ev.location, minute_key)
            if dedup_key in seen_tracking_keys:
                continue
            seen_tracking_keys.add(dedup_key)
            actor = _actor_label(ev.created_by, "Логист / 物流专员")
            loc_zh, loc_ru = _split_bilingual(ev.location)
            k_zh, k_ru, k_en = _lbl(TRACKING_STATUS_LABELS, ev.status_code)
            if ev.status_code == "SCANNED_CHECKPOINT" or (ev.location or "").startswith("EAN/QR:"):
                import re
                raw_loc = ev.location or ""
                if "fn=" in raw_loc and "s=" in raw_loc:
                    m_amt = re.search(r"s=([0-9]+(?:\.[0-9]+)?)", raw_loc)
                    amt_txt = f"（金额 {m_amt.group(1)}）" if m_amt else ""
                    amt_ru = f" ({m_amt.group(1)})" if m_amt else ""
                    t_zh = f"批次 {ev.shipment.number} 扫码登记票据凭证{amt_txt}"
                    t_ru = f"Партия {ev.shipment.number}: привязан чек по QR{amt_ru}"
                    t_en = f"Batch {ev.shipment.number}: receipt QR bound{amt_ru}"
                elif " / " in raw_loc:
                    t_zh = loc_zh
                    t_ru = loc_ru
                    t_en = f"Batch {ev.shipment.number}: scan verified"
                else:
                    t_zh = f"批次 {ev.shipment.number} 完成扫码核验"
                    t_ru = f"Партия {ev.shipment.number}: выполнено сканирование"
                    t_en = f"Batch {ev.shipment.number}: scan verified"
            else:
                loc_zh = _truncate_clean(loc_zh, 40)
                loc_ru = _truncate_clean(loc_ru, 40)
                t_zh = f"口岸轨迹更新：{loc_zh}（{k_zh}）"
                t_ru = f"Трекинг: {loc_ru} ({k_ru})"
                t_en = f"Tracking update: {loc_ru} ({k_en})"
            events.append({
                "event_type": "tracking",
                "order_id": ev.shipment.order_id,
                "order_number": ev.shipment.order.number,
                "title_zh": t_zh,
                "title_ru": t_ru,
                "title_en": t_en,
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
            p_zh, p_ru, p_en = _lbl(PAYMENT_STATUS_LABELS, p.status)
            events.append({
                "event_type": "payment",
                "order_id": p.order_id,
                "order_number": p.order.number,
                "title_zh": f"结算单 {p.number}（{p.amount} {p.currency}）{p_zh}",
                "title_ru": f"Платёж {p.number} ({p.amount} {p.currency}): {p_ru}",
                "title_en": f"Payment {p.number} ({p.amount} {p.currency}): {p_en}",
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
        i_zh, i_ru, i_en = _lbl(INCIDENT_TYPE_LABELS, inc.incident_type)
        desc = _truncate_clean(inc.description, 80)
        events.append({
            "event_type": "incident",
            "order_id": inc.order_id,
            "order_number": inc.order.number,
            "title_zh": f"异常事件（{i_zh}）：{desc}",
            "title_ru": f"Инцидент ({i_ru}): {desc}",
            "title_en": f"Incident ({i_en}): {desc}",
            "actor_name": actor,
            "timestamp": ts.isoformat() if ts else "",
            "ts_dt": ts,
        })

    min_dt = timezone.make_aware(datetime(1970, 1, 1)) if timezone.is_aware(timezone.now()) else datetime(1970, 1, 1)
    events.sort(key=lambda e: e["ts_dt"] or min_dt, reverse=True)
    return events[:limit]
