from django.db.models import Q

from .models import Notification

CATEGORY_NTYPES = {
    "new_message": ("new_message",),
    "rfq": ("new_rfq", "new_offer", "offer_accepted"),
    "docs": ("doc_uploaded", "doc_verified", "doc_rejected"),
    "shipment": ("shipment",),
    "payment": ("payment_due", "payment_confirmed"),
    "incident": ("incident",),
    "company": ("company_review", "company_verified", "company_rejected"),
}

ROLE_NOTIFICATION_CATEGORIES = {
    "buyer": ("new_message", "rfq", "docs", "shipment", "payment", "incident", "company"),
    "supplier": ("new_message", "rfq", "docs", "shipment", "payment", "incident", "company"),
    "logistics": ("new_message", "docs", "shipment", "incident", "company"),
    "customs": ("new_message", "docs", "shipment", "incident", "company"),
    "finance": ("new_message", "payment", "incident", "company"),
    "admin": ("company", "incident", "new_message"),
}


def allowed_categories_for_role(role_code: str) -> tuple[str, ...]:
    return ROLE_NOTIFICATION_CATEGORIES.get(
        role_code or "",
        ("new_message", "incident", "company"),
    )


def allowed_ntypes_for_role(role_code: str) -> tuple[str, ...]:
    codes: list[str] = []
    for cat in allowed_categories_for_role(role_code):
        codes.extend(CATEGORY_NTYPES.get(cat, ()))
    return tuple(codes)


def scoped_notifications(user):
    """Return notifications scoped to the user's active role and active organization."""
    if not user or not user.is_authenticated:
        return Notification.objects.none()
    role = user.role_code
    qs = Notification.objects.filter(user=user, ntype__in=allowed_ntypes_for_role(role))
    if role in ("buyer", "supplier", "finance"):
        if user.company_id:
            qs = qs.filter(
                Q(order__isnull=True)
                | Q(order__buyer_company_id=user.company_id)
                | Q(order__supplier_company_id=user.company_id)
            )
        else:
            qs = qs.filter(order__isnull=True)
    return qs
