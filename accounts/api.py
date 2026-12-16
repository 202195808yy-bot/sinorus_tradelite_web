from django.contrib.auth import authenticate
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Device, User


class UserMeSerializer(serializers.ModelSerializer):
    role_code = serializers.CharField(read_only=True)
    company_name_ru = serializers.CharField(source="company.name_ru", read_only=True, default="")
    company_name_cn = serializers.CharField(source="company.name_cn", read_only=True, default="")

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
        )
        read_only_fields = ("id", "username", "email", "role_code", "company", "company_name_ru", "company_name_cn")


class MeAPIView(APIView):
    def get(self, request):
        return Response(UserMeSerializer(request.user).data)

    def patch(self, request):
        serializer = UserMeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class MobileAuthLoginAPIView(APIView):
    """Unified JWT login for both Android Kotlin (email+password) and React Native (username/email+password)."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        identifier = (request.data.get("username") or request.data.get("email") or request.data.get("login") or "").strip()
        password = request.data.get("password") or ""
        if not identifier or not password:
            return Response(
                {"detail": "Укажите логин/email и пароль. / 请输入用户名或邮箱和密码。"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        username = identifier
        if "@" in identifier:
            matched = User.objects.filter(email__iexact=identifier).first()
            if matched:
                username = matched.username

        user = authenticate(request=request, username=username, password=password)
        if not user or not user.is_active:
            return Response(
                {"detail": "Неверные учётные данные. / 账号或密码错误。"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "role": user.role_code,
                "username": user.username,
                "profile": UserMeSerializer(user).data,
            }
        )


class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = ("id", "platform", "os_version", "app_version", "push_token", "last_seen_at")


class DeviceViewSet(viewsets.ModelViewSet):
    serializer_class = DeviceSerializer

    def get_queryset(self):
        return Device.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
