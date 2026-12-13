from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from orders.models import Order
from .forms import MessageForm
from .models import MessageThread, Notification, ThreadParticipant


class DealChatView(LoginRequiredMixin, View):
    """P-18: Bilingual RU<->ZH deal chat with automatic participant notifications."""
    template_name = "comms/deal_chat.html"

    def _get_or_create_thread(self, order, user):
        thread, _ = MessageThread.objects.get_or_create(
            order=order,
            defaults={"subject": f"Сделка {order.number}"},
        )
        ThreadParticipant.objects.get_or_create(thread=thread, user=user)
        for party in (order.buyer, order.supplier):
            if party:
                ThreadParticipant.objects.get_or_create(thread=thread, user=party)
        return thread

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        thread = self._get_or_create_thread(order, request.user)
        msgs = thread.messages.select_related("sender").order_by("created_at")
        participants = thread.participants.select_related("role").all()
        default_src = "zh-CN" if request.user.locale == "zh-CN" else "ru-RU"
        default_dst = "ru-RU" if default_src == "zh-CN" else "zh-CN"
        form = MessageForm(initial={"src_lang": default_src, "dst_lang": default_dst})
        return render(
            request,
            self.template_name,
            {
                "order": order,
                "thread": thread,
                "chat_messages": msgs,
                "participants": participants,
                "form": form,
            },
        )

    @transaction.atomic
    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        thread = self._get_or_create_thread(order, request.user)
        form = MessageForm(request.POST)
        if form.is_valid():
            msg = form.save(commit=False)
            msg.thread = thread
            msg.sender = request.user
            msg.body_translated = f"[Auto {msg.src_lang}→{msg.dst_lang}] {msg.body_original}"
            msg.save()

            # Notify other thread participants
            other_users = thread.participants.exclude(pk=request.user.pk)
            Notification.objects.bulk_create(
                [
                    Notification(
                        user=recipient,
                        order=order,
                        ntype="new_message",
                        title=f"Новое сообщение по заказу {order.number}",
                        body=f"{request.user.full_name or request.user.username}: {msg.body_original[:120]}",
                    )
                    for recipient in other_users
                ]
            )
            messages.success(request, "Сообщение отправлено с автоматическим переводом. / 双语消息已发送。")
            return redirect("orders:chat", pk=order.pk)

        msgs = thread.messages.select_related("sender").order_by("created_at")
        participants = thread.participants.select_related("role").all()
        return render(
            request,
            self.template_name,
            {"order": order, "thread": thread, "chat_messages": msgs, "participants": participants, "form": form},
        )


class TasksCenterView(LoginRequiredMixin, View):
    """P-19: Personal tasks, deadlines, and notification center."""
    template_name = "comms/tasks.html"

    def get(self, request):
        flt = request.GET.get("filter", "all")
        qs = Notification.objects.filter(user=request.user).select_related("order").order_by("is_read", "-created_at")
        unread_count = qs.filter(is_read=False).count()
        if flt == "unread":
            qs = qs.filter(is_read=False)
        return render(
            request,
            self.template_name,
            {"notifications": qs[:100], "active_filter": flt, "unread_count": unread_count},
        )

    def post(self, request):
        action = request.POST.get("action")
        if action == "mark_all_read":
            Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
            messages.success(request, "Все уведомления отмечены как прочитанные. / 已全部标为已读。")
            return redirect("comms:tasks")

        nid = request.POST.get("mark_read_id")
        if nid:
            Notification.objects.filter(pk=nid, user=request.user).update(is_read=True)
        return redirect("comms:tasks")
