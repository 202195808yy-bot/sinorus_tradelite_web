from rest_framework import serializers, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Device, User


class UserMeSerializer(serializers.ModelSerializer):
    role_code = serializers.CharField(read_only=True)
    company_name_ru = serializers.CharField(source="company.name_ru", read_only=True, default="")
    company_name_cn = serializers.CharField(source="company.name_cn", read_only=True, default="")

    class Meta:
        model = User
        fields = ("id", "username", "full_name", "email", "phone", "locale", "role_code", "company_name_ru", "company_name_cn")


class MeAPIView(APIView):
    def get(self, request):
        return Response(UserMeSerializer(request.user).data)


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
