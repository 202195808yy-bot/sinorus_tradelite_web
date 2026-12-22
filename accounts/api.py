from django.conf import settings
from django.contrib.auth import authenticate
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .auth_security import (
    MAX_LOGIN_ATTEMPTS,
    OTP_TTL_SECONDS,
    check_lockout,
    clear_login_failures,
    get_client_ip,
    get_permissions_for_role,
    get_user_organizations,
    issue_otp,
    lockout_message,
    record_login_failure,
    resolve_user,
    switch_user_organization,
    verify_otp,
)
from .models import Device, User


class UserMeSerializer(serializers.ModelSerializer):
    role_code = serializers.CharField(read_only=True)
    company_name_ru = serializers.CharField(source="company.name_ru", read_only=True, default="")
    company_name_cn = serializers.CharField(source="company.name_cn", read_only=True, default="")
    permissions = serializers.SerializerMethodField()
    organizations = serializers.SerializerMethodField()

    def get_permissions(self, obj):
        return get_permissions_for_role(obj.role_code)

    def get_organizations(self, obj):
        return get_user_organizations(obj)

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "full_name",
            "email",
            "phone",
            "locale",
            "role_code",
            "company",
            "company_name_ru",
            "company_name_cn",
            "permissions",
            "organizations",
        )
        read_only_fields = (
            "id", "username", "email", "role_code", "company",
            "company_name_ru", "company_name_cn", "permissions", "organizations",
        )


class MeAPIView(APIView):
    def get(self, request):
        return Response(UserMeSerializer(request.user).data)

    def patch(self, request):
        serializer = UserMeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


def _jwt_payload_for_user(user: User, auth_method: str = "password") -> dict:
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "role": user.role_code,
        "username": user.username,
        "auth_method": auth_method,
        "profile": UserMeSerializer(user).data,
    }


def _register_mobile_device(user, request):
    """Auto-register or refresh the calling mobile client in accounts.Device on JWT login."""
    data = request.data if hasattr(request, "data") else {}
    ua = (request.META.get("HTTP_USER_AGENT") or "").lower()
    raw_platform = (data.get("platform") or "").strip().lower()
    if not raw_platform:
        if "ios" in ua or "iphone" in ua:
            raw_platform = "ios"
        elif "reactnative" in ua or "expo" in ua:
            raw_platform = "react-native"
        else:
            raw_platform = "android"
    platform = raw_platform[:16]
    os_version = (data.get("os_version") or "").strip()[:32]
    if not os_version and "okhttp" in ua:
        os_version = "Android"
    app_version = (data.get("app_version") or "1.0.0").strip()[:24] or "1.0.0"
    push_token = (data.get("push_token") or "").strip()[:255] or None

    try:
        if push_token:
            Device.objects.update_or_create(
                push_token=push_token,
                defaults={
                    "user": user,
                    "platform": platform,
                    "os_version": os_version,
                    "app_version": app_version,
                },
            )
        else:
            existing = (
                Device.objects.filter(user=user, platform=platform, os_version=os_version)
                .order_by("-last_seen_at")
                .first()
            )
            if existing:
                existing.app_version = app_version
                existing.save(update_fields=["app_version", "last_seen_at"])
            else:
                Device.objects.create(
                    user=user,
                    platform=platform,
                    os_version=os_version,
                    app_version=app_version,
                )
    except Exception:
        pass


class MobileAuthLoginAPIView(APIView):
    """Unified JWT login (email/username + password OR otp_code) with brute-force attempt lockout."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        identifier = (request.data.get("username") or request.data.get("email") or request.data.get("login") or "").strip()
        password = request.data.get("password") or ""
        otp_code = (request.data.get("otp_code") or request.data.get("code") or "").strip()
        ip = get_client_ip(request)

        if not identifier:
            return Response(
                {"detail": "Укажите логин или рабочий email. / 请输入用户名或工作邮箱。"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Support OTP directly on /auth/login/ if otp_code is supplied
        if otp_code and not password:
            user, err, http_code = verify_otp(identifier, otp_code, ip)
            if err:
                return Response({"detail": err, "locked": http_code == 429}, status=http_code)
            _register_mobile_device(user, request)
            return Response(_jwt_payload_for_user(user, auth_method="otp"))

        if not password:
            return Response(
                {"detail": "Укажите пароль или одноразовый код. / 请输入密码或一次性验证码。"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        locked, retry_after, _ = check_lockout(identifier, ip)
        if locked:
            return Response(
                {"detail": lockout_message(retry_after), "locked": True, "retry_after": retry_after},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        matched = resolve_user(identifier)
        username = matched.username if matched else identifier
        user = authenticate(request=request, username=username, password=password)
        if not user or not user.is_active:
            now_locked, remaining, retry = record_login_failure(identifier, ip, request=request)
            if now_locked:
                return Response(
                    {"detail": lockout_message(retry), "locked": True, "retry_after": retry, "remaining_attempts": 0},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            return Response(
                {
                    "detail": f"Неверные учётные данные (осталось попыток: {remaining} из {MAX_LOGIN_ATTEMPTS}). / 账号或密码错误（剩余尝试次数：{remaining}/{MAX_LOGIN_ATTEMPTS}）。",
                    "locked": False,
                    "remaining_attempts": remaining,
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        clear_login_failures(identifier, ip)
        clear_login_failures(user.username, ip)
        if user.email:
            clear_login_failures(user.email, ip)
        _register_mobile_device(user, request)
        return Response(_jwt_payload_for_user(user, auth_method="password"))


class MobileOtpRequestAPIView(APIView):
    """Request a 6-digit one-time verification code for email/username login."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        identifier = (request.data.get("username") or request.data.get("email") or request.data.get("login") or "").strip()
        if not identifier:
            return Response(
                {"detail": "Укажите логин или рабочий email. / 请输入用户名或工作邮箱。"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ip = get_client_ip(request)
        user, code, err, http_code = issue_otp(identifier, ip)
        if err:
            return Response({"detail": err, "locked": http_code == 429}, status=http_code)

        payload = {
            "detail": f"Одноразовый код отправлен на {user.email or user.username} (действует 5 мин). / 一次性验证码已发送至 {user.email or user.username}（5 分钟内有效）。",
            "expires_in": OTP_TTL_SECONDS,
            "target": user.email or user.username,
        }
        import os
        if settings.DEBUG or os.getenv("ALLOW_DEMO_OTP", "True").lower() == "true":
            payload["demo_otp"] = code
        return Response(payload, status=status.HTTP_200_OK)


class MobileOtpVerifyAPIView(APIView):
    """Verify 6-digit one-time code and issue JWT access + refresh tokens."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        identifier = (request.data.get("username") or request.data.get("email") or request.data.get("login") or "").strip()
        code = (request.data.get("otp_code") or request.data.get("code") or "").strip()
        if not identifier or not code:
            return Response(
                {"detail": "Укажите логин/email и 6-значный код. / 请输入账号/邮箱及 6 位一次性验证码。"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ip = get_client_ip(request)
        user, err, http_code = verify_otp(identifier, code, ip)
        if err:
            return Response({"detail": err, "locked": http_code == 429}, status=http_code)
        _register_mobile_device(user, request)
        return Response(_jwt_payload_for_user(user, auth_method="otp"), status=status.HTTP_200_OK)


class UserOrganizationListAPIView(APIView):
    """List all enterprise organizations associated with the authenticated user."""

    def get(self, request):
        return Response({
            "active_company_id": request.user.company_id,
            "active_role": request.user.role_code,
            "permissions": get_permissions_for_role(request.user.role_code),
            "organizations": get_user_organizations(request.user),
        })


class SwitchOrganizationAPIView(APIView):
    """Switch active enterprise organization and re-issue JWT + updated profile/permissions."""

    def post(self, request):
        raw_id = request.data.get("company_id")
        try:
            company_id = int(raw_id)
        except (TypeError, ValueError):
            return Response(
                {"detail": "Укажите корректный company_id. / 请提供有效的企业组织 ID。"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        membership, err, http_code = switch_user_organization(request.user, company_id, ip=get_client_ip(request))
        if err:
            return Response({"detail": err}, status=http_code)
        payload = _jwt_payload_for_user(request.user, auth_method="org_switch")
        payload["detail"] = (
            f"Организация переключена: {membership.company.name_ru} ({membership.role.code}). / "
            f"已切换至：{membership.company.name_cn or membership.company.name_ru}（{membership.role.name_cn}）。"
        )
        return Response(payload, status=status.HTTP_200_OK)


class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = ("id", "platform", "os_version", "app_version", "push_token", "last_seen_at")
        extra_kwargs = {
            "push_token": {"validators": []},  # Handled via idempotent upsert in perform_create / register_token
        }


class DeviceViewSet(viewsets.ModelViewSet):
    serializer_class = DeviceSerializer

    def get_queryset(self):
        return Device.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        push_token = (serializer.validated_data.get("push_token") or "").strip() or None
        if push_token:
            device, _ = Device.objects.update_or_create(
                push_token=push_token,
                defaults={
                    "user": self.request.user,
                    "platform": serializer.validated_data.get("platform", "android"),
                    "os_version": serializer.validated_data.get("os_version", ""),
                    "app_version": serializer.validated_data.get("app_version", "1.0.0"),
                },
            )
            serializer.instance = device
        else:
            serializer.save(user=self.request.user)

    from rest_framework.decorators import action as _drf_action

    @_drf_action(detail=False, methods=["post"], url_path="register-token")
    def register_token(self, request):
        """Idempotently register or refresh an FCM device push token for the authenticated user."""
        push_token = (request.data.get("push_token") or request.data.get("token") or "").strip()[:255]
        if not push_token:
            return Response(
                {"detail": "push_token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        platform = (request.data.get("platform") or "android").strip().lower()[:16] or "android"
        os_version = (request.data.get("os_version") or "").strip()[:32]
        app_version = (request.data.get("app_version") or "1.0.0").strip()[:24] or "1.0.0"

        device, created = Device.objects.update_or_create(
            push_token=push_token,
            defaults={
                "user": request.user,
                "platform": platform,
                "os_version": os_version,
                "app_version": app_version,
            },
        )
        return Response(
            DeviceSerializer(device).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @_drf_action(detail=False, methods=["post"], url_path="unregister-token")
    def unregister_token(self, request):
        """Detach an FCM push token on mobile logout so the device stops receiving pushes."""
        push_token = (request.data.get("push_token") or request.data.get("token") or "").strip()[:255]
        if not push_token:
            return Response({"detail": "push_token is required."}, status=status.HTTP_400_BAD_REQUEST)
        updated = Device.objects.filter(user=request.user, push_token=push_token).update(push_token=None)
        return Response({"status": "unregistered", "cleared": updated}, status=status.HTTP_200_OK)
