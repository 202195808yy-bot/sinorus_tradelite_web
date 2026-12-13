from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.views import _scoped_orders
from orders.models import Order
from .forms import MessageForm
from .models import Message, MessageThread, Notification, ThreadParticipant

# FR-037: Standard RU<->ZH cross-border trade quick templates
TRADE_TEMPLATES = [
    {
        "code": "packing_list",
        "ru": "Просим подтвердить упаковочный лист и вес нетто/брутто перед отгрузкой.",
        "cn": "请发运前确认装箱单及净重/毛重数据。",
    },
    {
        "code": "dispatched",
        "ru": "Груз загружен и отправлен со склада в Харбине, трек-номер обновлён.",
        "cn": "货物已在哈尔滨仓装车发运，运单号已更新。",
    },
    {
        "code": "customs_ok",
        "ru": "Таможенное оформление на пункте пропуска Маньчжурия завершено, груз выпущен.",
        "cn": "满洲里口岸报关清关已完成，海关已放行。",
    },
    {
        "code": "payment_slip",
        "ru": "Просим направить платёжное поручение (SWIFT/CNAPS) для сверки оплаты.",
        "cn": "请发送银行付款水单（SWIFT/CNAPS）以便财务核销。",
    },
    {
        "code": "delivered_ok",
        "ru": "Груз получен в полном объёме, замечаний по качеству и упаковке нет.",
        "cn": "货物已全数签收，品质与包装核验无误。",
    },
]

_RU_TO_CN = {t["ru"]: t["cn"] for t in TRADE_TEMPLATES}
_CN_TO_RU = {t["cn"]: t["ru"] for t in TRADE_TEMPLATES}


def _translate_trade_message(text: str, src_lang: str, dst_lang: str) -> str:
    """FR-036: Translate known trade phrases directly or annotate automatic RU<->ZH translation."""
    clean = text.strip()
    if src_lang.startswith("ru") and dst_lang.startswith("zh") and clean in _RU_TO_CN:
        return _RU_TO_CN[clean]
    if src_lang.startswith("zh") and dst_lang.startswith("ru") and clean in _CN_TO_RU:
        return _CN_TO_RU[clean]
    return f"[Auto {src_lang}→{dst_lang}] {clean}"


class ChatListView(LoginRequiredMixin, View):
    """M7 Global Chat Center: list all deal threads accessible to the user with latest message preview."""
    template_name = "comms/chat_list.html"

    def get(self, request):
        q = request.GET.get("q", "").strip()
        scoped_orders = _scoped_orders(request.user)
        threads_qs = (
            MessageThread.objects.filter(Q(order__in=scoped_orders) | Q(participants=request.user))
            .distinct()
            .select_related("order", "order__buyer_company", "order__supplier_company")
            .annotate(
                msg_count=Count("messages", distinct=True),
                participant_count=Count("participants", distinct=True),
            )
            .order_by("-updated_at")
        )
        if q:
            threads_qs = threads_qs.filter(
                Q(subject__icontains=q)
                | Q(order__number__icontains=q)
                | Q(order__buyer_company__name_ru__icontains=q)
                | Q(order__supplier_company__name_ru__icontains=q)
            )

        threads = list(threads_qs[:50])
        for th in threads:
            th.last_msg = th.messages.select_related("sender").order_by("-created_at").first()

        # Also offer quick-start chat links for active orders without threads yet
        existing_order_ids = {th.order_id for th in threads}
        orders_without_chat = (
            scoped_orders.exclude(pk__in=existing_order_ids)
            .select_related("buyer_company", "supplier_company")
            .order_by("-created_at")[:6]
        )

        return render(
            request,
            self.template_name,
            {
                "threads": threads,
                "orders_without_chat": orders_without_chat,
                "q": q,
            },
        )


class DealChatView(LoginRequiredMixin, View):
    """P-18 (M7): Bilingual RU<->ZH deal chat with trade templates, search, and notifications."""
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
        q = request.GET.get("q", "").strip()
        msgs = thread.messages.select_related("sender").order_by("created_at")
        if q:
            msgs = msgs.filter(Q(body_original__icontains=q) | Q(body_translated__icontains=q))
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
                "templates": TRADE_TEMPLATES,
                "q": q,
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
            msg.body_translated = _translate_trade_message(msg.body_original, msg.src_lang, msg.dst_lang)
            msg.save()
            thread.save(update_fields=["updated_at"])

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
            {
                "order": order,
                "thread": thread,
                "chat_messages": msgs,
                "participants": participants,
                "templates": TRADE_TEMPLATES,
                "q": "",
                "form": form,
            },
        )


class TasksCenterView(LoginRequiredMixin, View):
    """P-19 (M8): Personal tasks, deadlines, type-filtered notifications, and cleanup."""
    template_name = "comms/tasks.html"

    def get(self, request):
        flt = request.GET.get("filter", "all")
        ntype = request.GET.get("ntype", "").strip()
        base_qs = Notification.objects.filter(user=request.user).select_related("order").order_by("is_read", "-created_at")
        unread_count = base_qs.filter(is_read=False).count()
        read_count = base_qs.filter(is_read=True).count()
        qs = base_qs
        if flt == "unread":
            qs = qs.filter(is_read=False)
        if ntype:
            qs = qs.filter(ntype=ntype)
        return render(
            request,
            self.template_name,
            {
                "notifications": qs[:100],
                "active_filter": flt,
                "active_ntype": ntype,
                "unread_count": unread_count,
                "read_count": read_count,
            },
        )

    def post(self, request):
        action = request.POST.get("action")
        if action == "mark_all_read":
            Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
            messages.success(request, "Все уведомления отмечены как прочитанные. / 已全部标为已读。")
            return redirect("comms:tasks")

        if action == "clear_read":
            deleted, _ = Notification.objects.filter(user=request.user, is_read=True).delete()
            messages.info(request, f"Удалено прочитанных уведомлений: {deleted}. / 已清理 {deleted} 条已读通知。")
            return redirect("comms:tasks")

        nid = request.POST.get("mark_read_id")
        if nid:
            Notification.objects.filter(pk=nid, user=request.user).update(is_read=True)
        return redirect("comms:tasks")
