"""RBAC mixins and decorators enforcing Stage 2 & Stage 5 access matrix (R1..R6)."""
from functools import wraps
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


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
