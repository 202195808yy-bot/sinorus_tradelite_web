"""Celery async tasks for FX cache refresh (N13 -> N7) and 1C:Enterprise ERP sync (N5 -> N10)."""
from __future__ import annotations

from typing import Any

from django.core.cache import cache

from sinorus_tradelite.celery import shared_task

_ERP_LOCK_TTL = 120


@shared_task(
    name="finance.tasks.refresh_fx_rates_cache_async",
    queue="default",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def refresh_fx_rates_cache_async() -> dict[str, Any]:
    """Force-refresh CBR / ER-API FX rates into the N7 Redis 7 cache."""
    from .fx import get_live_fx_rates

    return get_live_fx_rates(force_refresh=True)


@shared_task(
    name="finance.tasks.sync_order_to_1c_async",
    queue="default",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def sync_order_to_1c_async(order_id: int) -> dict[str, Any]:
    """Asynchronously sync an Order & reconciliation summary to N10 1C:Enterprise."""
    from orders.models import Order
    from .erp_1c import push_order_to_1c

    lock_key = f"task:erp1c:order:{order_id}"
    if not cache.add(lock_key, "1", timeout=_ERP_LOCK_TTL):
        return {"status": "skipped_in_flight", "order_id": order_id}

    try:
        order = (
            Order.objects.select_related("buyer_company", "supplier_company")
            .prefetch_related("payments")
            .filter(pk=order_id)
            .first()
        )
        if order is None:
            return {"status": "order_not_found", "order_id": order_id}
        return push_order_to_1c(order)
    finally:
        cache.delete(lock_key)


@shared_task(
    name="finance.tasks.sync_payment_to_1c_async",
    queue="default",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def sync_payment_to_1c_async(payment_id: int) -> dict[str, Any]:
    """Asynchronously sync a confirmed Payment settlement to N10 1C:Enterprise."""
    from .erp_1c import push_payment_to_1c
    from .models import Payment

    lock_key = f"task:erp1c:payment:{payment_id}"
    if not cache.add(lock_key, "1", timeout=_ERP_LOCK_TTL):
        return {"status": "skipped_in_flight", "payment_id": payment_id}

    try:
        payment = (
            Payment.objects.select_related("order", "order__buyer_company", "order__supplier_company")
            .filter(pk=payment_id)
            .first()
        )
        if payment is None:
            return {"status": "payment_not_found", "payment_id": payment_id}
        return push_payment_to_1c(payment)
    finally:
        cache.delete(lock_key)
