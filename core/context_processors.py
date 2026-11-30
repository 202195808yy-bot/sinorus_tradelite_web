from comms.models import Notification


def navigation_context(request):
    if not request.user.is_authenticated:
        return {"unread_notifications": 0, "user_role": ""}
    unread = Notification.objects.filter(user=request.user, is_read=False).count()
    return {
        "unread_notifications": unread,
        "user_role": request.user.role_code,
    }
