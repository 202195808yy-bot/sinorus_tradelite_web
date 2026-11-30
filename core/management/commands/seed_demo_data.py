"""Seed demo data for SinoRus TradeLite (6 roles, RU/CN companies, catalog, RFQ, offers, order)."""
from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Company, Consent, Role, User
from catalog.models import Category, Product
from comms.models import Message, MessageThread, Notification, ThreadParticipant
from documents.models import DocumentType
from finance.models import Payment
from logistics.models import Shipment, TrackingEvent
from orders.models import Order, OrderStage
from procurement.models import Offer, Request


class Command(BaseCommand):
    help = "Populate demo records for all 6 roles and an end-to-end Russia-China trade deal."

    def handle(self, *args, **options):
        roles_spec = [
            ("buyer", "Покупатель", "采购商"),
            ("supplier", "Поставщик", "供应商"),
            ("logistics", "Логистический оператор", "物流服务商"),
            ("customs", "Таможенный представитель", "报关代理"),
            ("finance", "Финансовый специалист", "财务专员"),
            ("admin", "Администратор платформы", "平台管理员"),
        ]
        roles = {}
        for code, nr, nc in roles_spec:
            roles[code], _ = Role.objects.get_or_create(code=code, defaults={"name_ru": nr, "name_cn": nc})

        ru_buyer, _ = Company.objects.get_or_create(
            inn="3328012345",
            defaults={
                "name_ru": "ООО «ВладимирТекстильИмпорт»",
                "name_cn": "弗拉基米尔纺织进口有限公司",
                "country": "RU",
                "address": "г. Владимир, ул. Горького, д. 87",
                "verified_at": timezone.now(),
            },
        )
        cn_supplier, _ = Company.objects.get_or_create(
            inn="9123010001",
            defaults={
                "name_ru": "Хэйлунцзян Текстиль",
                "name_cn": "黑龙江纺织有限公司",
                "country": "CN",
                "address": "Harbin, Heilongjiang, China",
                "verified_at": timezone.now(),
            },
        )
        ru_carrier, _ = Company.objects.get_or_create(
            inn="7701987654",
            defaults={
                "name_ru": "ООО «ЕвразияТрансЛогистик»",
                "name_cn": "欧亚跨境物流有限公司",
                "country": "RU",
                "address": "Забайкальск / Москва",
                "verified_at": timezone.now(),
            },
        )

        demo_users = [
            ("buyer_ivan", "Иван Иванов", "buyer", ru_buyer, "ru-RU", False),
            ("supplier_li", "Ли Вэй (Li Wei)", "supplier", cn_supplier, "zh-CN", False),
            ("logistics_sergey", "Сергей Петров", "logistics", ru_carrier, "ru-RU", False),
            ("customs_elena", "Елена Смирнова", "customs", ru_carrier, "ru-RU", False),
            ("finance_olga", "Ольга Соколова", "finance", ru_buyer, "ru-RU", False),
            ("admin_yao", "Янь Яо", "admin", ru_buyer, "ru-RU", True),
        ]
        users = {}
        for uname, fname, rcode, comp, loc, is_su in demo_users:
            u, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "full_name": fname,
                    "email": f"{uname}@tradelite.local",
                    "role": roles[rcode],
                    "company": comp,
                    "locale": loc,
                    "is_staff": is_su,
                    "is_superuser": is_su,
                },
            )
            if created:
                u.set_password("TradeLite2026!")
                u.save()
                Consent.objects.create(user=u, purpose="pdn_processing_152fz", doc_version="2026.1")
            users[rcode] = u

        cat, _ = Category.objects.get_or_create(
            code="CAT-01",
            defaults={"name_ru": "Текстильное сырьё", "name_cn": "纺织原料"},
        )
        Product.objects.get_or_create(
            supplier_company=cn_supplier,
            hs_code="5201009000",
            defaults={
                "category": cat,
                "title_ru": "Хлопковое волокно, сорт 2",
                "title_cn": "二级棉纤维",
                "unit": "шт.",
                "moq": Decimal("500.000"),
            },
        )

        doc_types = [
            ("INVOICE", "Коммерческий инвойс", "商业发票", True),
            ("PACKING", "Упаковочный лист", "装箱单", True),
            ("CONTRACT", "Внешнеторговый контракт", "外贸合同", True),
            ("CERT_ORIG", "Сертификат происхождения", "原产地证书", True),
        ]
        for code, nr, nc, req in doc_types:
            DocumentType.objects.get_or_create(code=code, defaults={"name_ru": nr, "name_cn": nc, "is_required": req})

        today = timezone.localdate()
        rfq, _ = Request.objects.get_or_create(
            number="TR-2026-0418",
            defaults={
                "buyer": users["buyer"],
                "company": ru_buyer,
                "title": "Хлопковое волокно, сорт 2",
                "category_code": "CAT-01",
                "qty": Decimal("2500.000"),
                "qty_min": Decimal("500.000"),
                "qty_max": Decimal("2500.000"),
                "unit": "шт.",
                "target_price": Decimal("85000.00"),
                "currency": "CNY",
                "incoterms": "FOB",
                "deadline": today + timedelta(days=14),
                "status": "confirmed",
            },
        )
        offer, _ = Offer.objects.get_or_create(
            request=rfq,
            supplier=users["supplier"],
            defaults={
                "supplier_company": cn_supplier,
                "price": Decimal("82300.00"),
                "currency": "CNY",
                "moq": Decimal("500.000"),
                "lead_days": 12,
                "incoterms": "FOB",
                "valid_until": today + timedelta(days=20),
                "status": "accepted",
            },
        )
        order, created = Order.objects.get_or_create(
            number="TR-2026-0402",
            defaults={
                "request": rfq,
                "offer": offer,
                "buyer": users["buyer"],
                "supplier": users["supplier"],
                "buyer_company": ru_buyer,
                "supplier_company": cn_supplier,
                "total_amount": Decimal("82300.00"),
                "currency": "CNY",
                "status": "in_progress",
                "signed_at": timezone.now(),
            },
        )
        if created:
            for idx, scode in enumerate(["RFQ_CONFIRMED", "PRODUCTION", "PACKAGING", "DISPATCHED", "CUSTOMS", "DELIVERED"]):
                OrderStage.objects.create(
                    order=order,
                    stage_code=scode,
                    planned_date=today + timedelta(days=(idx + 1) * 3),
                    status="completed" if idx < 2 else "pending",
                    actor=users["supplier"] if idx < 2 else None,
                )
            shipment = Shipment.objects.create(
                order=order,
                number="PL-2026-0917",
                carrier=ru_carrier,
                vehicle_no="A482MP 33",
                tracking_no="CN-RU-20260917",
                created_by=users["logistics"],
                status="in_transit",
            )
            TrackingEvent.objects.create(
                shipment=shipment,
                location="МАПП Забайкальск / 满洲里口岸",
                status_code="BORDER_CLEARED",
                source="web",
                created_by=users["logistics"],
            )
            Payment.objects.get_or_create(
                number="INV-0391",
                defaults={
                    "order": order,
                    "amount": Decimal("82300.00"),
                    "currency": "CNY",
                    "method": "bank_transfer",
                    "status": "pending",
                },
            )
            thread = MessageThread.objects.create(order=order, subject=f"Сделка {order.number}")
            for rcode in ("buyer", "supplier", "logistics", "customs"):
                ThreadParticipant.objects.create(thread=thread, user=users[rcode])
            Message.objects.create(
                thread=thread,
                sender=users["supplier"],
                body_original="货物已打包完成，准备发往满洲里口岸。",
                body_translated="Груз упакован и готов к отправке на МАПП Забайкальск.",
                src_lang="zh-CN",
                dst_lang="ru-RU",
            )
            Notification.objects.create(
                user=users["buyer"],
                order=order,
                ntype="payment_due",
                title="Подтвердить оплату по счёту INV-0391",
                body="Ожидается подтверждение оплаты на сумму 82 300 CNY.",
            )

        self.stdout.write(self.style.SUCCESS("Demo data seeded successfully (password: TradeLite2026!)."))
