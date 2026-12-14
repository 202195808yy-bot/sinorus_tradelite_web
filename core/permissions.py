"""RBAC mixins and decorators enforcing Stage 2 & Stage 5 access matrix (R1..R6)."""
from functools import wraps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def check_consent_blocked(request, purposes=("pdn_processing_152fz", "crossborder_deal_exchange"), redirect_to="accounts:profile"):
    """Return a redirect response if the user has explicitly revoked any required 152-FZ/PIPL consent."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return None
    if "pdn_processing_152fz" in purposes and user.has_revoked_consent("pdn_processing_152fz"):
        messages.error(
            request,
            "Согласие на обработку ПДн (152-ФЗ) отозвано: аккаунт в режиме чтения. Восстановите согласие в профиле. / 您已撤回个人信息处理授权，当前账号处于只读受限模式，请先在 M1 个人资料中恢复授权。",
        )
        return redirect(redirect_to)
    if "crossborder_deal_exchange" in purposes and user.has_revoked_consent("crossborder_deal_exchange"):
        messages.error(
            request,
            "Согласие на трансграничный обмен данными отозвано. Восстановите его в профиле перед отправкой. / 您已撤回跨境交易数据共享授权，无法发起新的跨境业务提交，请先在 M1 个人资料中恢复授权。",
        )
        return redirect(redirect_to)
    return None


def has_role(user, *roles: str) -> bool:
    """Return True if authenticated user holds one of the allowed role codes (or no restriction)."""
    if not user or not user.is_authenticated:
        return False
    if not roles:
        return True
    return getattr(user, "role_code", "") in roles


class RoleRequiredMixin(LoginRequiredMixin):
    """CBV mixin enforcing authentication and role-based access (returns 403 on mismatch)."""
    allowed_roles: tuple[str, ...] = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if self.allowed_roles and not has_role(request.user, *self.allowed_roles):
            raise PermissionDenied("Недостаточно прав для доступа к разделу.")
        return super().dispatch(request, *args, **kwargs)


def role_required(*roles: str):
    """FBV decorator enforcing authentication and role-based access (returns 403 on mismatch)."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path(), login_url=settings.LOGIN_URL)
            if roles and not has_role(request.user, *roles):
                raise PermissionDenied("Недостаточно прав для выполнения операции.")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator
