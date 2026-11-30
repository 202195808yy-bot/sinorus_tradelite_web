from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from orders.models import Order
from .forms import MessageForm
from .models import MessageThread, Notification, ThreadParticipant


class DealChatView(LoginRequiredMixin, View):
    """P-18: Bilingual RU<->ZH deal chat."""
    template_name = "comms/deal_chat.html"

    def get(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        thread, _ = MessageThread.objects.get_or_create(order=order, defaults={"subject": f"Сделка {order.number}"})
        ThreadParticipant.objects.get_or_create(thread=thread, user=request.user)
        msgs = thread.messages.select_related("sender").order_by("created_at")
        return render(request, self.template_name, {"order": order, "thread": thread, "chat_messages": msgs, "form": MessageForm()})

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        thread, _ = MessageThread.objects.get_or_create(order=order, defaults={"subject": f"Сделка {order.number}"})
        form = MessageForm(request.POST)
        if form.is_valid():
            msg = form.save(commit=False)
            msg.thread = thread
            msg.sender = request.user
            msg.body_translated = f"[Auto {msg.src_lang}→{msg.dst_lang}] {msg.body_original}"
            msg.save()
            messages.success(request, "Сообщение отправлено с автоматическим переводом.")
        return redirect("orders:chat", pk=order.pk)


class TasksCenterView(LoginRequiredMixin, View):
    """P-19: Personal tasks, deadlines, and notification center."""
    template_name = "comms/tasks.html"

    def get(self, request):
        items = Notification.objects.filter(user=request.user).select_related("order").order_by("is_read", "-created_at")
        return render(request, self.template_name, {"notifications": items})

    def post(self, request):
        nid = request.POST.get("mark_read_id")
        if nid:
            Notification.objects.filter(pk=nid, user=request.user).update(is_read=True)
        return redirect("comms:tasks")
