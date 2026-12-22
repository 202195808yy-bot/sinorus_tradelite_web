"""Shared authentication security helpers: email/username resolution, brute-force lockout, and one-time OTP."""
import hashlib
import hmac
import secrets
import time
from typing import Optional, Tuple

from django.conf import settings
from django.core.cache import cache

from admin_panel.models import AuditLog
from .models import Company, User, UserOrganization

ROLE_PERMISSIONS = {
    "buyer": ["rfq.create", "offer.compare", "order.sign", "document.upload", "payment.view", "chat.send"],
    "supplier": ["offer.create", "order.execute", "document.upload", "chat.send"],
    "logistics": ["shipment.track", "barcode.scan", "order.execute", "document.upload", "offline.sync"],
    "customs": ["document.verify", "order.customs", "shipment.view"],
    "finance": ["payment.confirm", "order.view", "document.view"],
    "admin": ["rfq.create", "offer.compare", "order.sign", "order.execute", "shipment.track", "barcode.scan", "document.verify", "payment.confirm", "admin.manage"],
}


def get_permissions_for_role(role_code: str) -> list:
    return list(ROLE_PERMISSIONS.get(role_code or "", []))


def generate_company_invite_code(company: Company) -> str:
    """Derive a zero-schema-change HMAC-signed invite code for a company: SR-<id>-<6HEX>."""
    if not company or not company.pk:
        return ""
    seed = f"sinorus-invite:{company.pk}:{company.created_at.strftime('%Y%m%d') if company.created_at else '2026'}"
    sig = hmac.new(settings.SECRET_KEY.encode("utf-8"), seed.encode("utf-8"), hashlib.sha256).hexdigest()[:6].upper()
    return f"SR-{company.pk}-{sig}"


def resolve_company_by_invite_code(raw_code: str) -> Optional[Company]:
    """Validate an HMAC-signed company invite code and return the matching Company."""
    code = (raw_code or "").strip().upper()
    parts = code.split("-")
    if len(parts) != 3 or parts[0] != "SR" or not parts[1].isdigit():
        return None
    comp = Company.objects.filter(pk=int(parts[1])).first()
    if not comp or comp.inn in ("0000000001", "0000000002"):
        return None
    expected = generate_company_invite_code(comp)
    if not hmac.compare_digest(expected, code):
        return None
    return comp


def ensure_primary_membership(user: User) -> None:
    if user and user.is_authenticated and user.company_id and user.role_id:
        UserOrganization.objects.get_or_create(
            user=user,
            company_id=user.company_id,
            defaults={"role_id": user.role_id, "is_primary": True},
        )
        # Shared Chinese export finance specialist (finance_zhou) is authorized across CN supplier companies
        if user.username == "finance_zhou":
            for cn_comp in Company.objects.filter(country="CN").exclude(inn__in=("0000000001", "0000000002")):
                UserOrganization.objects.get_or_create(
                    user=user,
                    company=cn_comp,
                    defaults={"role_id": user.role_id, "is_primary": cn_comp.pk == user.company_id},
                )


def get_user_organizations(user: User) -> list:
    if not user or not user.is_authenticated:
        return []
    ensure_primary_membership(user)
    rows = (
        UserOrganization.objects.filter(user=user)
        .select_related("company", "role")
        .order_by("-is_primary", "company__id")
    )
    return [
        {
            "company_id": m.company_id,
            "name_ru": m.company.name_ru,
            "name_cn": m.company.name_cn,
            "country": m.company.country,
            "role_code": m.role.code,
            "role_name_ru": m.role.name_ru,
            "role_name_cn": m.role.name_cn,
            "is_active": m.company_id == user.company_id,
            "is_primary": m.is_primary,
            "permissions": get_permissions_for_role(m.role.code),
        }
        for m in rows
    ]


def switch_user_organization(user: User, company_id: int, ip: str = "local"):
    """Switch active company & role for a user if they hold an active UserOrganization membership."""
    ensure_primary_membership(user)
    membership = (
        UserOrganization.objects.filter(user=user, company_id=company_id)
        .select_related("company", "role")
        .first()
    )
    if not membership:
        return None, "Нет доступа к выбранной организации. / 您未关联该企业组织，无权切换。", 403

    old_company_id = user.company_id
    old_role = user.role_code
    user.company = membership.company
    user.role = membership.role
    user.save(update_fields=["company", "role"])

    try:
        AuditLog.objects.create(
            actor=user,
            action="organization_switched",
            target_model="Company",
            target_id=membership.company_id,
            details={
                "from_company_id": old_company_id,
                "to_company_id": membership.company_id,
                "to_company_ru": membership.company.name_ru,
                "from_role": old_role,
                "to_role": membership.role.code,
            },
            ip_address=ip if ip != "local" else None,
        )
    except Exception:
        pass
    return membership, None, 200

MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60  # 15 minutes
OTP_TTL_SECONDS = 5 * 60   # 5 minutes


def get_client_ip(request) -> str:
    if request is None:
        return "local"
    xff = (request.META.get("HTTP_X_FORWARDED_FOR") or "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return (request.META.get("REMOTE_ADDR") or "local").strip()


def resolve_user(identifier: str) -> Optional[User]:
    """Resolve user by work email or username (case-insensitive)."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    if "@" in ident:
        return User.objects.filter(email__iexact=ident).first()
    return User.objects.filter(username__iexact=ident).first() or User.objects.filter(email__iexact=ident).first()


def _bucket_hash(identifier: str, ip: str) -> str:
    norm = f"{(identifier or '').strip().lower()}|{(ip or 'local').strip()}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


def _fail_key(identifier: str, ip: str) -> str:
    return f"auth:fail:{_bucket_hash(identifier, ip)}"


def _lock_key(identifier: str, ip: str) -> str:
    return f"auth:lock:{_bucket_hash(identifier, ip)}"


def _otp_key(user_id: int) -> str:
    return f"auth:otp:u:{user_id}"


def check_lockout(identifier: str, ip: str) -> Tuple[bool, int, int]:
    """Return (is_locked, retry_after_seconds, attempts_used)."""
    lock_until = cache.get(_lock_key(identifier, ip))
    now = int(time.time())
    if lock_until and int(lock_until) > now:
        return True, int(lock_until) - now, MAX_LOGIN_ATTEMPTS
    attempts = int(cache.get(_fail_key(identifier, ip)) or 0)
    return False, 0, attempts


def record_login_failure(identifier: str, ip: str, request=None) -> Tuple[bool, int, int]:
    """Record a failed auth attempt. Return (is_now_locked, remaining_attempts, retry_after_seconds)."""
    fkey = _fail_key(identifier, ip)
    attempts = int(cache.get(fkey) or 0) + 1
    cache.set(fkey, attempts, timeout=LOCKOUT_SECONDS)
    if attempts >= MAX_LOGIN_ATTEMPTS:
        until = int(time.time()) + LOCKOUT_SECONDS
        cache.set(_lock_key(identifier, ip), until, timeout=LOCKOUT_SECONDS)
        user = resolve_user(identifier)
        try:
            AuditLog.objects.create(
                actor=user,
                action="auth_lockout",
                target_model="User",
                target_id=user.pk if user else 0,
                details={"identifier": identifier, "attempts": attempts, "lockout_seconds": LOCKOUT_SECONDS},
                ip_address=ip if ip != "local" else None,
            )
        except Exception:
            pass
        return True, 0, LOCKOUT_SECONDS
    return False, max(0, MAX_LOGIN_ATTEMPTS - attempts), 0


def clear_login_failures(identifier: str, ip: str) -> None:
    cache.delete(_fail_key(identifier, ip))
    cache.delete(_lock_key(identifier, ip))


def lockout_message(retry_after: int) -> str:
    mins = max(1, (retry_after + 59) // 60)
    return (
        f"Превышено число попыток входа ({MAX_LOGIN_ATTEMPTS}). Повторите через {mins} мин. / "
        f"登录尝试次数过多（已达 {MAX_LOGIN_ATTEMPTS} 次上限），账号已临时锁定，请 {mins} 分钟后再试。"
    )


def issue_otp(identifier: str, ip: str) -> Tuple[Optional[User], Optional[str], Optional[str], int]:
    """Generate and cache a 6-digit one-time verification code.
    Returns (user, otp_code, error_message, http_status).
    """
    locked, retry_after, _ = check_lockout(identifier, ip)
    if locked:
        return None, None, lockout_message(retry_after), 429

    user = resolve_user(identifier)
    if not user or not user.is_active:
        return None, None, "Пользователь с таким логином/email не найден. / 未找到该账号或工作邮箱。", 404

    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(
        _otp_key(user.pk),
        {"code": code, "created_at": int(time.time())},
        timeout=OTP_TTL_SECONDS,
    )
    try:
        AuditLog.objects.create(
            actor=user,
            action="auth_otp_issued",
            target_model="User",
            target_id=user.pk,
            details={"email": user.email, "ttl_seconds": OTP_TTL_SECONDS},
            ip_address=ip if ip != "local" else None,
        )
    except Exception:
        pass
    return user, code, None, 200


def verify_otp(identifier: str, code: str, ip: str) -> Tuple[Optional[User], Optional[str], int]:
    """Verify a one-time 6-digit code with attempt limiting and one-time consumption.
    Returns (user, error_message, http_status).
    """
    locked, retry_after, _ = check_lockout(identifier, ip)
    if locked:
        return None, lockout_message(retry_after), 429

    user = resolve_user(identifier)
    if not user or not user.is_active:
        now_locked, remaining, retry = record_login_failure(identifier, ip)
        if now_locked:
            return None, lockout_message(retry), 429
        return None, f"Неверный код или аккаунт (осталось попыток: {remaining}). / 账号或验证码错误（剩余尝试次数：{remaining}）。", 401

    payload = cache.get(_otp_key(user.pk))
    expected = (payload or {}).get("code") if isinstance(payload, dict) else None
    submitted = (code or "").strip()

    if not expected or not submitted or not hmac.compare_digest(str(expected), submitted):
        now_locked, remaining, retry = record_login_failure(identifier, ip)
        if now_locked:
            cache.delete(_otp_key(user.pk))
            return None, lockout_message(retry), 429
        if not expected:
            return None, f"Код истёк или не запрашивался (осталось попыток: {remaining}). / 验证码已过期或尚未获取（剩余尝试次数：{remaining}）。", 401
        return None, f"Неверный одноразовый код (осталось попыток: {remaining}). / 一次性验证码错误（剩余尝试次数：{remaining}）。", 401

    # Strictly one-time use: consume immediately and clear failure counters
    cache.delete(_otp_key(user.pk))
    clear_login_failures(identifier, ip)
    clear_login_failures(user.username, ip)
    if user.email:
        clear_login_failures(user.email, ip)
    try:
        AuditLog.objects.create(
            actor=user,
            action="auth_otp_verified",
            target_model="User",
            target_id=user.pk,
            details={"method": "otp"},
            ip_address=ip if ip != "local" else None,
        )
    except Exception:
        pass
    return user, None, 200
