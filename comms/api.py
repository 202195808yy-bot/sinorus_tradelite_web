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
        async_translate = self.request.query_params.get("async_translate", "").lower() in ("1", "true", "yes")

        if async_translate:
            translated = ""
        else:
            try:
                from .translator import translate_trade_message
                translated = translate_trade_message(orig, src, dst)
            except Exception:
                prefix = "[ZH перевод]" if dst.startswith("zh") else "[RU 翻译]"
                translated = f"{prefix} {orig}"

        from .models import ThreadParticipant

        msg = serializer.save(sender=self.request.user, body_translated=translated)
        thread = msg.thread
        thread.save(update_fields=["updated_at"])
        ThreadParticipant.objects.get_or_create(thread=thread, user=self.request.user)
        order = thread.order
        for party in (getattr(order, "buyer", None), getattr(order, "supplier", None)):
            if party is not None:
                ThreadParticipant.objects.get_or_create(thread=thread, user=party)
        other_users = thread.participants.exclude(pk=self.request.user.pk)
        notifications = Notification.objects.bulk_create(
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
        from sinorus_tradelite.celery import enqueue_task
        from .tasks import dispatch_push_notification_async, translate_message_async
        from .ws import broadcast_new_message

        broadcast_new_message(msg)
        if async_translate:
            enqueue_task(translate_message_async, msg.id)
        for notif in notifications:
            enqueue_task(dispatch_push_notification_async, notif.id)


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "order", "ntype", "title", "body", "is_read", "created_at")


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        from .scoping import scoped_notifications

        return scoped_notifications(self.request.user).order_by("-created_at")
