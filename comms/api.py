from rest_framework import serializers, viewsets

from .models import Message, MessageThread, Notification


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.full_name", read_only=True)

    class Meta:
        model = Message
        fields = ("id", "thread", "sender", "sender_name", "body_original", "body_translated", "src_lang", "dst_lang", "created_at")
        read_only_fields = ("sender", "body_translated")


class MessageThreadSerializer(serializers.ModelSerializer):
    messages = MessageSerializer(many=True, read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)

    class Meta:
        model = MessageThread
        fields = ("id", "order", "order_number", "subject", "messages")


class MessageThreadViewSet(viewsets.ModelViewSet):
    queryset = MessageThread.objects.select_related("order").prefetch_related("messages__sender").order_by("-updated_at")
    serializer_class = MessageThreadSerializer


class MessageViewSet(viewsets.ModelViewSet):
    queryset = Message.objects.select_related("sender", "thread").order_by("created_at")
    serializer_class = MessageSerializer

    def perform_create(self, serializer):
        orig = serializer.validated_data.get("body_original", "")
        src = serializer.validated_data.get("src_lang", "ru-RU")
        dst = serializer.validated_data.get("dst_lang", "zh-CN")
        try:
            from .translator import translate_trade_message
            translated = translate_trade_message(orig, src, dst)
        except Exception:
            prefix = "[ZH перевод]" if dst.startswith("zh") else "[RU 翻译]"
            translated = f"{prefix} {orig}"
        msg = serializer.save(sender=self.request.user, body_translated=translated)
        thread = msg.thread
        thread.save(update_fields=["updated_at"])
        other_users = thread.participants.exclude(pk=self.request.user.pk)
        Notification.objects.bulk_create(
            [
                Notification(
                    user=recipient,
                    order=thread.order,
                    ntype="new_message",
                    title=f"Новое сообщение по заказу {thread.order.number}",
                    body=f"{self.request.user.full_name or self.request.user.username}: {msg.body_original[:120]}",
                )
                for recipient in other_users
            ]
        )
        from .ws import broadcast_new_message

        broadcast_new_message(msg)


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "order", "ntype", "title", "body", "is_read", "created_at")


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        from .scoping import scoped_notifications

        return scoped_notifications(self.request.user).order_by("-created_at")
