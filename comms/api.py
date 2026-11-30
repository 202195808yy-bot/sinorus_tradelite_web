from rest_framework import serializers, viewsets
from .models import Message, Notification


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.full_name", read_only=True)

    class Meta:
        model = Message
        fields = ("id", "thread", "sender", "sender_name", "body_original", "body_translated", "src_lang", "dst_lang", "created_at")


class MessageViewSet(viewsets.ModelViewSet):
    queryset = Message.objects.select_related("sender", "thread").order_by("created_at")
    serializer_class = MessageSerializer


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "order", "ntype", "title", "body", "is_read", "created_at")


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user).order_by("-created_at")
