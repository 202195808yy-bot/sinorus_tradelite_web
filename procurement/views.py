import csv
import re
from datetime import timedelta
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone, translation
from django.views import View

from accounts.models import User
from catalog.models import Product
from comms.models import Notification
from finance.fx import get_live_fx_rates
from comms.translator import translate_trade_message
from core.permissions import RoleRequiredMixin, check_consent_blocked
from orders.models import Order, OrderStage
from .forms import OfferSubmitForm, RFQCreateForm
from .models import Offer, Request

_HAS_CYR_RE = re.compile(r"[А-Яа-яЁё]")
_HAS_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

UNIT_RU_TO_ZH = {
    "шт.": "件",
    "шт": "件",
    "pcs": "件",
    "pc": "件",
    "компл.": "套",
    "компл": "套",
    "set": "套",
    "кг": "公斤",
    "kg": "公斤",
    "т": "吨",
    "t": "吨",
    "м": "米",
    "m": "米",
    "м²": "平方米",
    "m²": "平方米",
    "м³": "立方米",
    "m³": "立方米",
    "рул.": "卷",
    "roll": "卷",
    "кор.": "箱",
    "box": "箱",
    "уп.": "包",
    "pack": "包",
    "боч.": "桶",
    "drum": "桶",
    "пал.": "托盘",
    "pallet": "托盘",
}
UNIT_ZH_TO_RU = {
    "件": "шт.",
    "个": "шт.",
    "台": "шт.",
    "pcs": "шт.",
    "pc": "шт.",
    "套": "компл.",
    "set": "компл.",
    "公斤": "кг",
    "千克": "кг",
    "kg": "кг",
    "吨": "т",
    "t": "т",
    "米": "м",
    "m": "м",
    "平方米": "м²",
    "m²": "м²",
    "立方米": "м³",
    "m³": "м³",
    "卷": "рул.",
    "roll": "рул.",
    "箱": "кор.",
    "box": "кор.",
    "包": "уп.",
    "pack": "уп.",
    "桶": "боч.",
    "drum": "боч.",
    "托盘": "пал.",
    "pallet": "пал.",
}
UNIT_TO_EN = {
    "шт.": "pcs",
    "шт": "pcs",
    "件": "pcs",
    "个": "pcs",
    "台": "pcs",
    "компл.": "set",
    "компл": "set",
    "套": "set",
    "кг": "kg",
    "公斤": "kg",
    "千克": "kg",
    "т": "t",
    "吨": "t",
    "м": "m",
    "米": "m",
    "м²": "m²",
    "平方米": "m²",
    "м³": "m³",
    "立方米": "m³",
    "рул.": "roll",
    "卷": "roll",
    "кор.": "box",
    "箱": "box",
    "уп.": "pack",
    "包": "pack",
    "боч.": "drum",
    "桶": "drum",
    "пал.": "pallet",
    "托盘": "pallet",
}


def get_request_lang(request) -> str:
    cookie_lang = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
    if cookie_lang in ("ru", "zh-hans", "en"):
        return cookie_lang
    lang = (translation.get_language() or "ru").lower()
    if lang.startswith("zh"):
        return "zh-hans"
    if lang.startswith("en"):
        return "en"
    return "ru"


def _is_zh_request(request) -> bool:
    return get_request_lang(request) == "zh-hans"


def localize_unit_for_lang(unit: str, lang: str) -> str:
    raw = (unit or "").strip()
    if not raw:
        return "件" if lang == "zh-hans" else ("pcs" if lang == "en" else "шт.")
    low = raw.lower()
    if lang == "zh-hans":
        return UNIT_RU_TO_ZH.get(raw, UNIT_RU_TO_ZH.get(low, raw))
    if lang == "en":
        return UNIT_TO_EN.get(raw, UNIT_TO_EN.get(low, raw))
    return UNIT_ZH_TO_RU.get(raw, UNIT_ZH_TO_RU.get(low, raw))


INCOTERMS_INFO = {
    "CIF": {
        "zh-hans": ("CIF 到岸价", "含运费与保险，不含进口清关"),
        "ru": ("CIF (фрахт + страховка)", "Доставка и страховка до порта, без таможни"),
        "en": ("CIF (Cost, Insurance & Freight)", "Freight & insurance to port, excl. customs"),
    },
    "FOB": {
        "zh-hans": ("FOB 离岸价", "交货至装运港船上，海运由买方承担"),
        "ru": ("FOB (борт судна)", "Погрузка в порту отправки, фрахт покупателя"),
        "en": ("FOB (Free On Board)", "Loaded at origin port, buyer pays freight"),
    },
    "EXW": {
        "zh-hans": ("EXW 工厂交货", "买方自提，承担全部运费与清关"),
        "ru": ("EXW (самовывоз)", "Вся логистика и таможня за счёт покупателя"),
        "en": ("EXW (Ex Works)", "Buyer handles pickup, freight & customs"),
    },
    "DAP": {
        "zh-hans": ("DAP 目的地交货", "卖方运至指定地点，买方负责清关"),
        "ru": ("DAP (доставка до места)", "Доставка до пункта, таможня покупателя"),
        "en": ("DAP (Delivered at Place)", "Delivered to place, buyer clears customs"),
    },
    "DDP": {
        "zh-hans": ("DDP 完税后交货", "包运费、清关及关税（门到门）"),
        "ru": ("DDP (под ключ с пошлиной)", "Доставка, таможня и пошлины продавца"),
        "en": ("DDP (Delivered Duty Paid)", "Door-to-door incl. customs & duties"),
    },
}


def _localize_incoterms(code: str, lang: str) -> tuple[str, str]:
    key = (code or "").strip().upper()
    entry = INCOTERMS_INFO.get(key)
    if not entry:
        return (key or "—", "")
    return entry.get(lang, entry["ru"])


def _localize_unit(unit: str, is_zh: bool) -> str:
    return localize_unit_for_lang(unit, "zh-hans" if is_zh else "ru")


def _auto_translate_rfq_title(title: str, src_prod=None) -> str:
    raw = (title or "").strip()
    if not raw:
        return ""
    if src_prod:
        if raw == src_prod.title_ru and src_prod.title_cn:
            return src_prod.title_cn
        if raw == src_prod.title_cn and src_prod.title_ru:
            return src_prod.title_ru
    has_cjk = bool(_HAS_CJK_RE.search(raw))
    has_cyr = bool(_HAS_CYR_RE.search(raw))
    if has_cjk and not has_cyr:
        res = translate_trade_message(raw, "zh-CN", "ru-RU")
        return "" if res.startswith("[Auto ") else res
    if has_cyr and not has_cjk:
        res = translate_trade_message(raw, "ru-RU", "zh-CN")
        return "" if res.startswith("[Auto ") else res
    return ""


def _attach_rfq_i18n(rfq: Request, is_zh: bool) -> None:
    raw = rfq.title or ""
    trans = (rfq.title_translated or "").strip()
    has_cjk = bool(_HAS_CJK_RE.search(raw))
    has_cyr = bool(_HAS_CYR_RE.search(raw))
    rfq.display_title = raw
    rfq.original_title_hint = ""
    if trans and trans != raw:
        if is_zh and has_cyr and not has_cjk:
            rfq.display_title = trans
            rfq.original_title_hint = raw
        elif (not is_zh) and has_cjk and not has_cyr:
            rfq.display_title = trans
            rfq.original_title_hint = raw
    rfq.display_unit = _localize_unit(rfq.unit, is_zh)


def _next_unique_number(model_cls, prefix: str) -> str:
    year = timezone.now().year
    seq = model_cls.objects.count() + 1001
    while True:
        candidate = f"{prefix}-{year}-{seq}"
        if not model_cls.objects.filter(number=candidate).exists():
            return candidate
        seq += 1


def _annotate_offers(offers, rfq, today):
    """Attach price/lead weighted score (0-100), target price delta %, and expiry flag."""
    if not offers:
        return None, None, None

    best_price = min(o.price for o in offers)
    best_lead_days = min(o.lead_days for o in offers)
    best_score = None

    for off in offers:
        off.is_expired = off.valid_until < today
        price_ratio = float(best_price) / float(off.price) if off.price else 0.0
        lead_ratio = float(best_lead_days) / float(off.lead_days) if off.lead_days else 0.0
        off.score = round((price_ratio * 65.0) + (lead_ratio * 35.0), 1)
        if not off.is_expired:
            best_score = off.score if best_score is None else max(best_score, off.score)

        if rfq.target_price and rfq.target_price > 0 and off.currency == rfq.currency:
            delta = (float(off.price) - float(rfq.target_price)) * 100.0 / float(rfq.target_price)
            off.target_diff_pct = round(delta, 1)
        else:
            off.target_diff_pct = None

    return best_price, best_lead_days, best_score


class RFQListView(RoleRequiredMixin, View):
    """P-08: List of Requests for Quotation (RFQ) with status filter, search, and pagination."""
    allowed_roles = ("buyer", "supplier", "admin")
    template_name = "procurement/rfq_list.html"

    def get(self, request):
        status_filter = request.GET.get("status", "").strip()
        q = request.GET.get("q", "").strip()
        company_id = request.GET.get("company", "").strip()
        date_from = request.GET.get("date_from", "").strip()
        date_to = request.GET.get("date_to", "").strip()
        mine = request.GET.get("mine", "") == "1"

        qs = (
            Request.objects.select_related("buyer", "company")
            .annotate(offers_count=Count("offers"))
            .order_by("-created_at")
        )
        if request.user.role_code == "buyer" and request.user.company_id:
            qs = qs.filter(company_id=request.user.company_id)
        elif mine and request.user.company_id:
            qs = qs.filter(company_id=request.user.company_id)

        counterparties = list(
            qs.values("company_id", "company__name_ru", "company__name_cn").distinct().order_by("company__name_ru")
        )

        if status_filter:
            qs = qs.filter(status=status_filter)
        if company_id.isdigit():
            qs = qs.filter(company_id=int(company_id))
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        if q:
            qs = qs.filter(
                Q(number__icontains=q)
                | Q(title__icontains=q)
                | Q(title_translated__icontains=q)
                | Q(category_code__icontains=q)
                | Q(company__name_ru__icontains=q)
                | Q(company__name_cn__icontains=q)
            )

        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))
        is_zh = _is_zh_request(request)
        for r in page_obj:
            _attach_rfq_i18n(r, is_zh)

        return render(
            request,
            self.template_name,
            {
                "rfqs": page_obj,
                "page_obj": page_obj,
                "total_rfqs": paginator.count,
                "status_choices": Request.Status.choices,
                "counterparties": counterparties,
                "active_status": status_filter,
                "active_company": company_id,
                "date_from": date_from,
                "date_to": date_to,
                "mine": mine,
                "q": q,
            },
        )


class RFQCreateView(RoleRequiredMixin, View):
    """P-09: Create new RFQ (Buyer only), optionally pre-filled from a catalog product."""
    allowed_roles = ("buyer",)
    template_name = "procurement/rfq_form.html"

    def _initial_from_product(self, request):
        product_id = request.GET.get("product")
        if not product_id:
            return {}
        product = Product.objects.select_related("category").filter(pk=product_id).first()
        if not product:
            return {}
        lang = get_request_lang(request)
        localized_title = (product.title_cn or product.title_ru) if lang == "zh-hans" else (product.title_ru or product.title_cn)
        initial = {
            "title": localized_title,
            "category_code": product.category.code,
            "unit": localize_unit_for_lang(product.unit, lang),
            "qty": product.moq,
            "qty_min": product.moq,
            "currency": product.ref_currency or "CNY",
        }
        if product.ref_price and product.moq:
            initial["target_price"] = (product.ref_price * product.moq).quantize(product.ref_price.__class__("0.01"))
        return initial

    def get(self, request):
        form = RFQCreateForm(initial=self._initial_from_product(request))
        return render(
            request,
            self.template_name,
            {"form": form, "source_product_id": request.GET.get("product", "")},
        )

    def post(self, request):
        blocked = check_consent_blocked(request)
        if blocked:
            return blocked
        form = RFQCreateForm(request.POST)
        source_product_id = (request.POST.get("source_product_id") or request.GET.get("product") or "").strip()
        if form.is_valid():
            src_prod = Product.objects.filter(pk=int(source_product_id)).first() if source_product_id.isdigit() else None
            obj = form.save(commit=False)
            obj.buyer = request.user
            obj.company = request.user.company
            obj.number = _next_unique_number(Request, "TR")
            obj.title_translated = _auto_translate_rfq_title(obj.title, src_prod=src_prod)
            obj.save()

            # Notify target supplier company when initiated from M2 catalog product
            if src_prod and src_prod.supplier_company_id != request.user.company_id:
                sup_users = User.objects.filter(
                    company_id=src_prod.supplier_company_id,
                    role__code="supplier",
                    is_active=True,
                )
                for su in sup_users:
                    Notification.objects.create(
                        user=su,
                        ntype="new_rfq",
                        title=f"Новый запрос RFQ {obj.number} / 收到新询价单：{obj.number}",
                        body=f"{obj.title} ({obj.qty} {obj.unit}) — {obj.company.name_ru} / {obj.company.name_cn or obj.company.name_ru}",
                    )

            messages.success(request, f"Запрос цены {obj.number} создан. / 询价单 {obj.number} 已发布。")
            return redirect("procurement:offers", pk=obj.pk)
        return render(request, self.template_name, {"form": form, "source_product_id": source_product_id})


class RFQCancelView(RoleRequiredMixin, View):
    """Cancel an open/quoted RFQ (only owning Buyer company or Admin; blocked once ordered)."""
    allowed_roles = ("buyer", "admin")

    @transaction.atomic
    def post(self, request, pk):
        rfq = get_object_or_404(Request, pk=pk)
        if request.user.role_code == "buyer" and rfq.company_id != request.user.company_id:
            raise PermissionDenied("Можно отменять только запросы своей компании.")

        if rfq.status == Request.Status.CONFIRMED or Order.objects.filter(request=rfq).exists():
            messages.warning(request, "Нельзя отменить RFQ, по которому уже создан заказ. / 已成单的询价单无法取消。")
            return redirect("procurement:offers", pk=rfq.pk)

        rfq.status = Request.Status.CANCELLED
        rfq.save(update_fields=["status", "updated_at"])
        rfq.offers.filter(status=Offer.Status.SENT).update(status=Offer.Status.REJECTED)
        messages.info(request, f"Запрос {rfq.number} отменён. / 询价单 {rfq.number} 已取消。")
        return redirect("procurement:offers", pk=rfq.pk)


class OfferCompareView(RoleRequiredMixin, View):
    """P-10: Submit supplier offer, export CSV, or compare & accept offer to create an Order."""
    allowed_roles = ("buyer", "supplier", "admin")
    template_name = "procurement/offer_compare.html"

    def _build_context(self, request, rfq, offer_form=None):
        _attach_rfq_i18n(rfq, _is_zh_request(request))
        today = timezone.localdate()
        sort = request.GET.get("sort", "price")
        role = request.user.role_code
        offers_qs = rfq.offers.select_related("supplier", "supplier_company").order_by("price", "lead_days")
        sealed_bid_mode = False
        other_buyer_mode = False
        if role == "supplier":
            offers_qs = offers_qs.filter(supplier_company_id=request.user.company_id)
            sealed_bid_mode = True
        elif role == "buyer" and rfq.company_id != request.user.company_id:
            offers_qs = offers_qs.none()
            other_buyer_mode = True
        offers = list(offers_qs)
        best_price, best_lead_days, best_score = _annotate_offers(offers, rfq, today)

        fx_rates = get_live_fx_rates()
        cny_to_rub = float(fx_rates.get("cny_to_rub") or 13.20)
        usd_to_cny = float(fx_rates.get("usd_to_cny") or 7.20)
        usd_to_rub = float(fx_rates.get("usd_to_rub") or 95.04)
        lang = get_request_lang(request)

        def _fmt_fx_equiv(amount_val, currency_code):
            if not amount_val:
                return ""
            amt = float(amount_val)
            cur = (currency_code or "").upper()
            if cur == "CNY":
                rub = round(amt * cny_to_rub)
                return f"≈ {rub:,} ₽" if lang == "ru" else f"≈ {rub:,} RUB"
            if cur == "RUB":
                cny = round(amt / cny_to_rub)
                return f"≈ ¥{cny:,} CNY"
            if cur == "USD":
                cny = round(amt * usd_to_cny)
                rub = round(amt * usd_to_rub)
                return f"≈ ¥{cny:,} / {rub:,} ₽" if lang == "ru" else f"≈ ¥{cny:,} / {rub:,} RUB"
            return ""

        for off in offers:
            off.fx_equiv = _fmt_fx_equiv(off.price, off.currency)
            off.incoterms_label, off.incoterms_desc = _localize_incoterms(off.incoterms, lang)
        rfq_target_fx = _fmt_fx_equiv(rfq.target_price, rfq.currency)
        rfq.incoterms_label, rfq.incoterms_desc = _localize_incoterms(rfq.incoterms, lang)

        if sort == "lead_days":
            offers.sort(key=lambda o: (o.lead_days, o.price))
        elif sort == "score":
            offers.sort(key=lambda o: (-o.score, o.price))
        else:
            offers.sort(key=lambda o: (o.price, o.lead_days))

        linked_order = Order.objects.filter(request=rfq).first()
        rfq_expired = bool(rfq.deadline and rfq.deadline < today)
        is_rfq_owner = role == "buyer" and rfq.company_id == request.user.company_id
        can_submit_offer = (
            role == "supplier"
            and not rfq_expired
            and rfq.status not in (Request.Status.CONFIRMED, Request.Status.CLOSED, Request.Status.CANCELLED)
            and linked_order is None
        )
        can_accept_offer = (
            is_rfq_owner
            and rfq.status not in (Request.Status.CONFIRMED, Request.Status.CANCELLED)
            and linked_order is None
        )
        can_cancel_rfq = (
            (role == "admin" or is_rfq_owner)
            and rfq.status not in (Request.Status.CONFIRMED, Request.Status.CLOSED, Request.Status.CANCELLED)
            and linked_order is None
        )
        return {
            "rfq": rfq,
            "offers": offers,
            "fx_rates": fx_rates,
            "rfq_target_fx": rfq_target_fx,
            "best_price": best_price,
            "best_lead_days": best_lead_days,
            "best_score": best_score,
            "sort": sort,
            "linked_order": linked_order,
            "rfq_expired": rfq_expired,
            "sealed_bid_mode": sealed_bid_mode,
            "other_buyer_mode": other_buyer_mode,
            "can_submit_offer": can_submit_offer,
            "can_accept_offer": can_accept_offer,
            "can_cancel_rfq": can_cancel_rfq,
            "offer_form": offer_form or OfferSubmitForm(initial={"currency": rfq.currency, "incoterms": rfq.incoterms}),
        }

    def _export_csv(self, rfq, offers):
        resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
        resp["Content-Disposition"] = f'attachment; filename="offers_{rfq.number}.csv"'
        writer = csv.writer(resp)
        writer.writerow(["RFQ", "Supplier (RU)", "Supplier (CN)", "Price", "Currency", "MOQ", "Lead Days", "Incoterms", "Valid Until", "Score", "Status"])
        for off in offers:
            writer.writerow([
                rfq.number,
                off.supplier_company.name_ru,
                off.supplier_company.name_cn,
                off.price,
                off.currency,
                off.moq,
                off.lead_days,
                off.incoterms,
                off.valid_until.isoformat(),
                off.score,
                off.status,
            ])
        return resp

    def get(self, request, pk):
        rfq = get_object_or_404(Request.objects.select_related("buyer", "company"), pk=pk)
        ctx = self._build_context(request, rfq)
        if request.GET.get("export") == "csv":
            return self._export_csv(rfq, ctx["offers"])
        return render(request, self.template_name, ctx)

    @transaction.atomic
    def post(self, request, pk):
        rfq = get_object_or_404(Request.objects.select_related("buyer", "company"), pk=pk)
        action = request.POST.get("action")

        if action == "accept_offer":
            if request.user.role_code != "buyer" or rfq.company_id != request.user.company_id:
                raise PermissionDenied("Утверждать предложения может только компания-покупатель, создавшая RFQ.")
            if rfq.status == Request.Status.CANCELLED:
                messages.warning(request, "Нельзя подтвердить предложение по отменённому RFQ. / 已取消的询价单无法选定报价。")
                return redirect("procurement:offers", pk=rfq.pk)

            existing_order = Order.objects.filter(request=rfq).first()
            if existing_order or rfq.status == Request.Status.CONFIRMED:
                messages.warning(request, "По данному RFQ уже подтверждено предложение. / 该询价单已选定报价。")
                if existing_order:
                    return redirect("orders:detail", pk=existing_order.pk)
                return redirect("procurement:offers", pk=rfq.pk)

            offer = get_object_or_404(Offer, pk=request.POST.get("offer_id"), request=rfq)
            if offer.valid_until < timezone.localdate():
                messages.error(request, "Срок действия этого предложения истёк. / 该供应商报价已过期，无法选定。")
                return redirect("procurement:offers", pk=rfq.pk)

            if rfq.company_id == offer.supplier_company_id:
                messages.error(
                    request,
                    "Покупатель и поставщик должны относиться к разным компаниям. / 采购方与供应方不能为同一企业。",
                )
                return redirect("procurement:offers", pk=rfq.pk)

            offer.status = Offer.Status.ACCEPTED
            offer.save(update_fields=["status", "updated_at"])
            rfq.offers.exclude(pk=offer.pk).filter(status=Offer.Status.SENT).update(status=Offer.Status.REJECTED)
            rfq.status = Request.Status.CONFIRMED
            rfq.save(update_fields=["status", "updated_at"])

            sig_sha256 = (request.POST.get("signature_sha256") or "").strip()[:128]
            order = Order.objects.create(
                number=_next_unique_number(Order, "ORD"),
                request=rfq,
                offer=offer,
                buyer=rfq.buyer,
                supplier=offer.supplier,
                buyer_company=rfq.company,
                supplier_company=offer.supplier_company,
                total_amount=offer.price,
                currency=offer.currency,
                status=Order.Status.IN_PROGRESS,
                signed_at=timezone.now(),
            )
            today = timezone.localdate()
            for idx, scode in enumerate(["RFQ_CONFIRMED", "PRODUCTION", "PACKAGING", "DISPATCHED", "CUSTOMS", "DELIVERED", "SETTLED"]):
                OrderStage.objects.create(
                    order=order,
                    stage_code=scode,
                    planned_date=today + timedelta(days=(idx + 1) * 3),
                    actual_date=today if scode == "RFQ_CONFIRMED" else None,
                    status=OrderStage.Status.COMPLETED if scode == "RFQ_CONFIRMED" else OrderStage.Status.PENDING,
                    actor=request.user if scode == "RFQ_CONFIRMED" else None,
                )

            from finance.models import ensure_order_payment
            ensure_order_payment(order)

            from admin_panel.models import AuditLog
            AuditLog.objects.create(
                actor=request.user,
                action="order_signed",
                target_model="Order",
                target_id=order.pk,
                details={
                    "order_number": order.number,
                    "offer_id": offer.pk,
                    "signature_sha256": sig_sha256,
                    "channel": "web",
                },
            )

            Notification.objects.create(
                user=offer.supplier,
                order=order,
                ntype="offer_accepted",
                title=f"Оферта принята: {order.number} / 报价已中标",
                body=f"Ваше предложение по {rfq.number} ({offer.price} {offer.currency}) подтверждено. / 您对 {rfq.number} 的报价已选定并生成订单。",
            )
            sig_note = f" (SHA-256 {sig_sha256[:12]}…)" if sig_sha256 else ""
            messages.success(
                request,
                f"Предложение подписано. Создан заказ {order.number}{sig_note}. / 已完成电子签约并生成订单 {order.number}{sig_note}。",
            )
            return redirect("orders:detail", pk=order.pk)

        if request.user.role_code == "supplier":
            blocked = check_consent_blocked(request)
            if blocked:
                return blocked
            if rfq.status in (Request.Status.CONFIRMED, Request.Status.CLOSED, Request.Status.CANCELLED):
                messages.warning(request, "Приём предложений по этому RFQ закрыт. / 该询价单已关闭报价。")
                return redirect("procurement:offers", pk=rfq.pk)
            if rfq.deadline and rfq.deadline < timezone.localdate():
                messages.error(request, "Срок приёма предложений по этому RFQ истёк. / 该询价单已超过报价截止日期，无法再提交报价。")
                return redirect("procurement:offers", pk=rfq.pk)
            form = OfferSubmitForm(request.POST)
            if form.is_valid():
                offer = form.save(commit=False)
                offer.request = rfq
                offer.supplier = request.user
                offer.supplier_company = request.user.company
                offer.save()
                if rfq.status in (Request.Status.DRAFT, Request.Status.OPEN):
                    rfq.status = Request.Status.QUOTED
                    rfq.save(update_fields=["status", "updated_at"])
                if rfq.buyer_id and rfq.buyer_id != request.user.pk:
                    Notification.objects.create(
                        user=rfq.buyer,
                        ntype="new_offer",
                        title=f"Новое предложение по {rfq.number} / 收到新供应商报价：{rfq.number}",
                        body=f"{offer.supplier_company.name_ru}: {offer.price} {offer.currency}, {offer.lead_days} дн. / {offer.supplier_company.name_cn or offer.supplier_company.name_ru}：{offer.price} {offer.currency}，交期 {offer.lead_days} 天",
                    )
                messages.success(request, "Коммерческое предложение отправлено. / 供应商报价已提交。")
                return redirect("procurement:offers", pk=rfq.pk)
            return render(request, self.template_name, self._build_context(request, rfq, offer_form=form))

        messages.error(request, "Операция недоступна для вашей роли. / 当前角色无权执行该操作。")
        return redirect("procurement:offers", pk=rfq.pk)
