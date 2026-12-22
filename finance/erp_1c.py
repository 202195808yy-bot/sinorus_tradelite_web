"""N10 — 1C:Enterprise ERP REST/JSON integration over TLS 1.3 (HTTPS :443).

Handles outbound order synchronization and payment/invoice settlement reconciliation
between SinoRus TradeLite (N4/N5) and 1C:Enterprise HTTP Services / OData API.
"""
from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


def _auth_headers() -> dict[str, str]:
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "User-Agent": "SinoRusTradeLite-1C-Connector/1.0",
    }
    token = getattr(settings, "ERP_1C_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
        return headers

    username = getattr(settings, "ERP_1C_USERNAME", "").strip()
    password = getattr(settings, "ERP_1C_PASSWORD", "").strip()
    if username:
        raw = f"{username}:{password}".encode("utf-8")
        headers["Authorization"] = f"Basic {base64.b64encode(raw).decode('ascii')}"
    return headers


def build_1c_order_payload(order: Any) -> dict[str, Any]:
    """Build a 1C:Enterprise order & mutual-settlement JSON payload."""
    payments = list(order.payments.all())
    confirmed_total = sum((p.amount for p in payments if p.status == "confirmed"), Decimal("0.00"))
    pending_total = sum((p.amount for p in payments if p.status in ("pending", "partial")), Decimal("0.00"))

    return {
        "schema": "1c_enterprise_order_v1",
        "synced_at": timezone.now().isoformat(),
        "order": {
            "id": order.id,
            "number": order.number,
            "status": order.status,
            "currency": order.currency,
            "total_amount": str(order.total_amount),
            "version": order.version,
            "signed_at": order.signed_at.isoformat() if order.signed_at else None,
        },
        "buyer": {
            "company_id": order.buyer_company_id,
            "name_ru": order.buyer_company.name_ru,
            "name_cn": order.buyer_company.name_cn,
            "inn": order.buyer_company.inn or "",
            "country": order.buyer_company.country,
        },
        "supplier": {
            "company_id": order.supplier_company_id,
            "name_ru": order.supplier_company.name_ru,
            "name_cn": order.supplier_company.name_cn,
            "inn": order.supplier_company.inn or "",
            "country": order.supplier_company.country,
        },
        "reconciliation": {
            "confirmed_total": str(confirmed_total),
            "pending_total": str(pending_total),
            "payments": [
                {
                    "number": p.number,
                    "amount": str(p.amount),
                    "currency": p.currency,
                    "status": p.status,
                    "bank_ref": p.bank_ref,
                    "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                }
                for p in payments
            ],
        },
    }


def build_1c_payment_reconciliation_payload(payment: Any) -> dict[str, Any]:
    """Build a 1C:Enterprise settlement / invoice reconciliation JSON document."""
    order = payment.order
    return {
        "schema": "1c_enterprise_settlement_v1",
        "synced_at": timezone.now().isoformat(),
        "payment": {
            "id": payment.id,
            "number": payment.number,
            "order_number": order.number,
            "amount": str(payment.amount),
            "currency": payment.currency,
            "method": payment.method,
            "status": payment.status,
            "bank_ref": payment.bank_ref,
            "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
            "version": payment.version,
        },
        "counterparties": {
            "buyer_inn": order.buyer_company.inn or "",
            "buyer_name_ru": order.buyer_company.name_ru,
            "supplier_inn": order.supplier_company.inn or "",
            "supplier_name_ru": order.supplier_company.name_ru,
        },
    }


def _post_json_to_1c(path: str, payload: dict[str, Any], timeout: float = 6.0) -> tuple[int, str]:
    base_url = getattr(settings, "ERP_1C_BASE_URL", "").strip().rstrip("/")
    url = f"{base_url}/{path.lstrip('/')}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_auth_headers(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        return exc.code, body


def _record_audit(action: str, target_model: str, target_id: int, details: dict[str, Any], actor=None) -> None:
    try:
        from admin_panel.models import AuditLog

        AuditLog.objects.create(
            actor=actor,
            action=action,
            target_model=target_model,
            target_id=target_id,
            details=details,
        )
    except Exception:
        logger.debug("AuditLog write skipped for %s %s:%s", action, target_model, target_id, exc_info=True)


def push_order_to_1c(order: Any, actor=None) -> dict[str, Any]:
    """Sync an Order and its settlement state to N10 1C:Enterprise."""
    payload = build_1c_order_payload(order)
    base_url = getattr(settings, "ERP_1C_BASE_URL", "").strip()
    if not base_url:
        _record_audit("erp_1c_sync_order", "Order", order.id, {"mode": "payload_ready", "number": order.number}, actor=actor)
        return {
            "configured": False,
            "status": "payload_ready",
            "order_number": order.number,
            "payload": payload,
        }

    status_code, resp_body = _post_json_to_1c("hs/tradelite/orders", payload)
    ok = 200 <= status_code < 300
    _record_audit(
        "erp_1c_sync_order",
        "Order",
        order.id,
        {"mode": "live", "http_status": status_code, "ok": ok, "number": order.number},
        actor=actor,
    )
    return {
        "configured": True,
        "status": "synced" if ok else "failed",
        "http_status": status_code,
        "order_number": order.number,
        "response": resp_body[:500],
    }


def push_payment_to_1c(payment: Any, actor=None) -> dict[str, Any]:
    """Sync a Payment settlement document to N10 1C:Enterprise."""
    payload = build_1c_payment_reconciliation_payload(payment)
    base_url = getattr(settings, "ERP_1C_BASE_URL", "").strip()
    if not base_url:
        _record_audit("erp_1c_sync_payment", "Payment", payment.id, {"mode": "payload_ready", "number": payment.number}, actor=actor)
        return {
            "configured": False,
            "status": "payload_ready",
            "payment_number": payment.number,
            "payload": payload,
        }

    status_code, resp_body = _post_json_to_1c("hs/tradelite/settlements", payload)
    ok = 200 <= status_code < 300
    _record_audit(
        "erp_1c_sync_payment",
        "Payment",
        payment.id,
        {"mode": "live", "http_status": status_code, "ok": ok, "number": payment.number},
        actor=actor,
    )
    return {
        "configured": True,
        "status": "synced" if ok else "failed",
        "http_status": status_code,
        "payment_number": payment.number,
        "response": resp_body[:500],
    }
