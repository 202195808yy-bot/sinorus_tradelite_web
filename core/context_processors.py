from comms.models import Notification
from .i18n import UI_TEXT, get_active_lang


def navigation_context(request):
    ui_lang = get_active_lang(request)
    ctx = {
        "ui_lang": ui_lang,
        "t": UI_TEXT[ui_lang],
        "unread_notifications": 0,
        "user_role": "",
    }
    if request.user.is_authenticated:
        ctx["unread_notifications"] = Notification.objects.filter(user=request.user, is_read=False).count()
        ctx["user_role"] = request.user.role_code
    return ctx
