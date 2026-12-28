from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from core.permissions import check_consent_blocked
from core.views import _scoped_orders
from orders.models import Order
from .forms import MessageForm
from .models import Message, MessageThread, Notification, ThreadParticipant
from .scoping import CATEGORY_NTYPES, allowed_categories_for_role, scoped_notifications
from .translator import TRADE_TEMPLATES, translate_trade_message


class TranslatePreviewView(LoginRequiredMixin, View):
    """AJAX endpoint for live RU<->ZH translation preview in M7 chat."""

    def post(self, request):
        text = (request.POST.get("text") or "").strip()
        src_lang = request.POST.get("src_lang", "ru-RU")
        dst_lang = request.POST.get("dst_lang", "zh-CN")
        if not text:
            return JsonResponse({"translated": ""})
        return JsonResponse({"translated": translate_trade_message(text, src_lang, dst_lang)})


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
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        thread = self._get_or_create_thread(order, request.user)
        q = request.GET.get("q", "").strip()
        msgs = thread.messages.select_related("sender").order_by("created_at")
        if q:
            msgs = msgs.filter(Q(body_original__icontains=q) | Q(body_translated__icontains=q))
        participants = thread.participants.select_related("role").all()
        cookie_lang = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        default_src = "zh-CN" if (cookie_lang == "zh-hans" or (not cookie_lang and request.user.locale == "zh-CN")) else "ru-RU"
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
        blocked = check_consent_blocked(request)
        if blocked:
            return blocked
        order = get_object_or_404(_scoped_orders(request.user), pk=pk)
        thread = self._get_or_create_thread(order, request.user)
        form = MessageForm(request.POST)
        if form.is_valid():
            msg = form.save(commit=False)
            msg.thread = thread
            msg.sender = request.user
            msg.body_translated = translate_trade_message(msg.body_original, msg.src_lang, msg.dst_lang)
            msg.save()
            thread.save(update_fields=["updated_at"])

            # Notify other thread participants
            other_users = thread.participants.exclude(pk=request.user.pk)
            created_notifs = Notification.objects.bulk_create(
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
            notif_ids = [n.id for n in created_notifs if n.id]

            def _dispatch_realtime() -> None:
                import logging

                from sinorus_tradelite.celery import enqueue_task
                from .tasks import dispatch_push_notification_async
                from .ws import broadcast_new_message

                _log = logging.getLogger(__name__)
                try:
                    broadcast_new_message(msg)
                except Exception:
                    _log.warning("Web chat WSS broadcast failed for msg %s", msg.pk, exc_info=True)
                for nid in notif_ids:
                    try:
                        enqueue_task(dispatch_push_notification_async, nid)
                    except Exception:
                        _log.warning("Web chat FCM dispatch failed for notification %s", nid, exc_info=True)

            transaction.on_commit(_dispatch_realtime)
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
    """P-19 (M8): Personal tasks, deadlines, role-scoped grouped notifications, and cleanup."""
    template_name = "comms/tasks.html"

    CATEGORY_NTYPES = CATEGORY_NTYPES

    def get(self, request):
        flt = request.GET.get("filter", "all")
        ntype = request.GET.get("ntype", "").strip()
        allowed_cats = allowed_categories_for_role(request.user.role_code)
        base_qs = scoped_notifications(request.user).select_related("order").order_by("is_read", "-created_at")
        unread_count = base_qs.filter(is_read=False).count()
        read_count = base_qs.filter(is_read=True).count()
        filtered_base = base_qs.filter(is_read=False) if flt == "unread" else base_qs

        cat_counts = {
            "all": filtered_base.count(),
            **{cat: filtered_base.filter(ntype__in=codes).count() for cat, codes in self.CATEGORY_NTYPES.items()},
        }

        qs = filtered_base
        if ntype:
            if ntype in allowed_cats and ntype in self.CATEGORY_NTYPES:
                qs = qs.filter(ntype__in=self.CATEGORY_NTYPES[ntype])
            elif ntype not in self.CATEGORY_NTYPES:
                qs = qs.filter(ntype=ntype)
            else:
                qs = qs.none()
        paginator = Paginator(qs, 10)
        page_obj = paginator.get_page(request.GET.get("page"))
        return render(
            request,
            self.template_name,
            {
                "notifications": page_obj,
                "page_obj": page_obj,
                "active_filter": flt,
                "active_ntype": ntype,
                "unread_count": unread_count,
                "read_count": read_count,
                "cat_counts": cat_counts,
                "allowed_categories": allowed_cats,
            },
        )

    def post(self, request):
        next_url = request.POST.get("next", "").strip()
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            target = next_url
        else:
            target = "comms:tasks"

        action = request.POST.get("action")
        user_qs = scoped_notifications(request.user)
        if action == "mark_all_read":
            user_qs.filter(is_read=False).update(is_read=True)
            messages.success(request, "Все уведомления отмечены как прочитанные. / 已全部标为已读。")
            return redirect(target)

        if action == "clear_read":
            deleted, _ = user_qs.filter(is_read=True).delete()
            messages.info(request, f"Удалено прочитанных уведомлений: {deleted}. / 已清理 {deleted} 条已读通知。")
            return redirect(target)

        nid = request.POST.get("mark_read_id")
        if nid:
            user_qs.filter(pk=nid).update(is_read=True)
        return redirect(target)
