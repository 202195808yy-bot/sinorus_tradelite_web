from django.db.models import Q
from django.utils import translation

from comms.models import Notification
from orders.models import Order


def navigation_context(request):
    current_lang = translation.get_language() or "ru"
    if not request.user.is_authenticated:
        return {
            "unread_notifications": 0,
            "active_orders_nav_count": 0,
            "user_role": "",
            "current_lang": current_lang,
        }

    user = request.user
    role = user.role_code
    unread = Notification.objects.filter(user=user, is_read=False).count()

    orders_qs = Order.objects.exclude(status__in=[Order.Status.COMPLETED, Order.Status.CANCELLED])
    if user.company_id and role in ("buyer", "supplier"):
        orders_qs = orders_qs.filter(Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id))

    return {
        "unread_notifications": unread,
        "active_orders_nav_count": orders_qs.count(),
        "user_role": role,
        "current_lang": current_lang,
    }
