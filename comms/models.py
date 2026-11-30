import uuid
from django.db import models

from accounts.models import User
from orders.models import Order


class MessageThread(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="threads")
    subject = models.CharField(max_length=200)
    participants = models.ManyToManyField(User, through="ThreadParticipant", related_name="message_threads")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "message_threads"
        verbose_name = "Диалог сделки"
        verbose_name_plural = "Диалоги сделок"

    def __str__(self):
        return self.subject


class ThreadParticipant(models.Model):
    thread = models.ForeignKey(MessageThread, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "thread_participants"
        constraints = [models.UniqueConstraint(fields=["thread", "user"], name="uq_thread_participant")]


class Message(models.Model):
    client_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    thread = models.ForeignKey(MessageThread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sent_messages")
    recipient = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="received_messages")
    body_original = models.TextField()
    body_translated = models.TextField(blank=True)
    src_lang = models.CharField(max_length=5, default="ru-RU")
    dst_lang = models.CharField(max_length=5, default="zh-CN")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "messages"
        indexes = [models.Index(fields=["thread", "created_at"])]
        verbose_name = "Сообщение"
        verbose_name_plural = "Сообщения"


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    order = models.ForeignKey(Order, on_delete=models.CASCADE, null=True, blank=True)
    ntype = models.CharField(max_length=24, default="info")
    title = models.CharField(max_length=150)
    body = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications"
        indexes = [models.Index(fields=["user", "is_read"])]
        verbose_name = "Уведомление"
        verbose_name_plural = "Уведомления"
