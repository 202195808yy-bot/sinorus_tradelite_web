"""RBAC mixins and decorators enforcing Stage 2 & Stage 5 access matrix (R1..R6)."""
from functools import wraps
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(LoginRequiredMixin):
    allowed_roles: tuple[str, ...] = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if self.allowed_roles and request.user.role_code not in self.allowed_roles:
            raise PermissionDenied("Недостаточно прав для доступа к разделу.")
        return super().dispatch(request, *args, **kwargs)


def role_required(*roles: str):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.contrib.auth.views import redirect_to_login
                return redirect_to_login(request.get_full_path())
            if roles and request.user.role_code not in roles:
                raise PermissionDenied("Недостаточно прав для выполнения операции.")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator
