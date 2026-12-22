"""Third-party logistics tracking provider adapters (extension hook).

Supports pluggable carrier APIs (CDEK, 17TRACK, SF Express International).
When API credentials are configured in environment variables, `fetch_events()`
can be called by `POST /api/v1/shipments/{id}/sync_carrier/` (or a scheduled
celery/cron job) to pull live milestones into `TrackingEvent` with
`source="api:<provider>"`.

When credentials are absent (e.g. demo/thesis environment or small cross-border
trucking fleets without open APIs), the system gracefully falls back to manual
mobile/web milestone reporting by logistics (R3) and customs (R4) operators.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class NormalizedTrackEvent:
    status_code: str
    location: str
    event_at: datetime | None = None
    provider_code: str = ""
    raw_payload: dict[str, Any] = field(default_factory=dict)


class BaseTrackingProvider(ABC):
    code: str = ""
    display_name_zh: str = ""
    display_name_ru: str = ""
    display_name_en: str = ""
    required_env_vars: tuple[str, ...] = ()

    def is_configured(self) -> bool:
        return bool(self.required_env_vars) and all(
            bool(os.environ.get(var, "").strip()) for var in self.required_env_vars
        )

    def metadata(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name_zh": self.display_name_zh,
            "name_ru": self.display_name_ru,
            "name_en": self.display_name_en,
            "configured": self.is_configured(),
            "required_env_vars": list(self.required_env_vars),
        }

    @abstractmethod
    def fetch_events(self, tracking_no: str) -> list[NormalizedTrackEvent]:
        """Fetch and normalize tracking milestones from the external carrier API."""
        raise NotImplementedError


class Track17Provider(BaseTrackingProvider):
    code = "17track"
    display_name_zh = "17TRACK 国际聚合"
    display_name_ru = "17TRACK (агрегатор)"
    display_name_en = "17TRACK Aggregator"
    required_env_vars = ("TRACK17_API_KEY",)

    def fetch_events(self, tracking_no: str) -> list[NormalizedTrackEvent]:
        if not self.is_configured():
            raise RuntimeError("TRACK17_API_KEY is not configured.")
        # Extension point: POST https://api.17track.net/track/v2.2/gettrackinfo
        # with header {"17token": os.environ["TRACK17_API_KEY"]}.
        return []


class CdekTrackingProvider(BaseTrackingProvider):
    code = "cdek"
    display_name_zh = "CDEK 俄罗斯专线"
    display_name_ru = "СДЭК (CDEK API v2)"
    display_name_en = "CDEK Russia Express"
    required_env_vars = ("CDEK_CLIENT_ID", "CDEK_CLIENT_SECRET")

    def fetch_events(self, tracking_no: str) -> list[NormalizedTrackEvent]:
        if not self.is_configured():
            raise RuntimeError("CDEK_CLIENT_ID / CDEK_CLIENT_SECRET are not configured.")
        # Extension point: OAuth2 token via https://api.cdek.ru/v2/oauth/token,
        # then GET https://api.cdek.ru/v2/orders?cdek_number=<tracking_no>.
        return []


class SfExpressIntlProvider(BaseTrackingProvider):
    code = "sf_intl"
    display_name_zh = "顺丰国际"
    display_name_ru = "SF Express Intl"
    display_name_en = "SF Express International"
    required_env_vars = ("SF_INTL_API_KEY",)

    def fetch_events(self, tracking_no: str) -> list[NormalizedTrackEvent]:
        if not self.is_configured():
            raise RuntimeError("SF_INTL_API_KEY is not configured.")
        # Extension point: SF International route query API.
        return []


class RzdRailTrackingProvider(BaseTrackingProvider):
    code = "rzd_rail"
    display_name_zh = "俄铁 / 中欧班列"
    display_name_ru = "РЖД / ЖД-контейнер"
    display_name_en = "RZD / CR Express Rail"
    required_env_vars = ("RZD_API_KEY",)

    def fetch_events(self, tracking_no: str) -> list[NormalizedTrackEvent]:
        if not self.is_configured():
            raise RuntimeError("RZD_API_KEY is not configured.")
        # Extension point: RZD / SMGS container & rail wagon tracking API.
        return []


PROVIDER_REGISTRY: dict[str, BaseTrackingProvider] = {
    p.code: p
    for p in (
        RzdRailTrackingProvider(),
        Track17Provider(),
        CdekTrackingProvider(),
        SfExpressIntlProvider(),
    )
}


def get_provider(code: str) -> BaseTrackingProvider | None:
    return PROVIDER_REGISTRY.get((code or "").strip().lower())


def list_providers() -> list[dict[str, Any]]:
    return [provider.metadata() for provider in PROVIDER_REGISTRY.values()]
