from django.conf import settings
from django.db.models import Q
from django.utils import translation

from accounts.auth_security import get_permissions_for_role, get_user_organizations
from accounts.models import Company
from comms.scoping import scoped_notifications
from orders.models import Order


def navigation_context(request):
    cookie_lang = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
    if cookie_lang in ("ru", "zh-hans", "en"):
        current_lang = cookie_lang
    else:
        current_lang = translation.get_language() or "ru"
    if not request.user.is_authenticated:
        return {
            "unread_notifications": 0,
            "active_orders_nav_count": 0,
            "pending_companies_count": 0,
            "company_unverified": False,
            "revoked_pdn": False,
            "revoked_crossborder": False,
            "user_role": "",
            "user_jurisdiction": "",
            "user_organizations": [],
            "active_org_permissions": [],
            "current_lang": current_lang,
        }

    user = request.user
    role = user.role_code
    unread = scoped_notifications(user).filter(is_read=False).count()

    orders_qs = Order.objects.exclude(status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED])
    if role in ("buyer", "supplier", "finance"):
        if user.company_id:
            orders_qs = orders_qs.filter(Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id))
        else:
            orders_qs = orders_qs.none()

    actor_country = user.company.country if user.company_id else Company.Country.RU
    pending_companies_count = (
        Company.objects.filter(verified_at__isnull=True, rejected_at__isnull=True, country=actor_country).count()
        if role == "admin"
        else 0
    )
    company_unverified = bool(user.company_id and role != "admin" and not user.company.verified_at)

    return {
        "unread_notifications": unread,
        "active_orders_nav_count": orders_qs.count(),
        "pending_companies_count": pending_companies_count,
        "company_unverified": company_unverified,
        "revoked_pdn": user.has_revoked_consent("pdn_processing_152fz"),
        "revoked_crossborder": user.has_revoked_consent("crossborder_deal_exchange"),
        "user_role": role,
        "user_jurisdiction": actor_country,
        "user_organizations": get_user_organizations(user),
        "active_org_permissions": get_permissions_for_role(role),
        "current_lang": current_lang,
    }
