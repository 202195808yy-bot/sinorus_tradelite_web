"""Celery async task for refreshing the 1-hour CBR FX rate cache (N5 -> N13 -> N7)."""
from __future__ import annotations

from typing import Any

from sinorus_tradelite.celery import shared_task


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
