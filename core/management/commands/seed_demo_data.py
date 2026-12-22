"""Seed demo data for SinoRus TradeLite (6 roles, RU/CN companies, catalog, RFQ, offers, order, and all 23 tables)."""
import hashlib
import uuid
from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Company, Consent, Device, Role, User, UserOrganization
from admin_panel.models import AuditLog, SyncLog
from catalog.models import Category, Product
from comms.models import Message, MessageThread, Notification, ThreadParticipant
from documents.models import Document, DocumentType
from finance.models import Payment
from logistics.models import Shipment, TrackingEvent
from orders.models import Incident, Order, OrderStage
from procurement.models import Offer, Request


class Command(BaseCommand):
    help = "Populate idempotent demo records across all 23 models and all 6 roles."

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
        cn_electronics, _ = Company.objects.get_or_create(
            inn="9144030002",
            defaults={
                "name_ru": "Шэньчжэнь Хуачуан Электроникс",
                "name_cn": "深圳华创电子科技有限公司",
                "country": "CN",
                "address": "Shenzhen, Guangdong, China",
                "verified_at": timezone.now(),
            },
        )
        cn_machinery, _ = Company.objects.get_or_create(
            inn="9123010003",
            defaults={
                "name_ru": "Харбин Прецизионное Машиностроение",
                "name_cn": "哈尔滨精密机电制造有限公司",
                "country": "CN",
                "address": "Harbin, Heilongjiang, China",
                "verified_at": timezone.now(),
            },
        )
        cn_consumer, _ = Company.objects.get_or_create(
            inn="9133070004",
            defaults={
                "name_ru": "Иу Хэнтун Товары для Дома",
                "name_cn": "义乌恒通日用百货有限公司",
                "country": "CN",
                "address": "Yiwu, Zhejiang, China",
                "verified_at": timezone.now(),
            },
        )
        cn_textile_qd, _ = Company.objects.get_or_create(
            inn="9137020005",
            defaults={
                "name_ru": "Циндао Хайсы Текстиль Импорт-Экспорт",
                "name_cn": "青岛海丝纺织进出口有限公司",
                "country": "CN",
                "address": "Qingdao, Shandong, China",
                "verified_at": timezone.now(),
            },
        )
        cn_bearing_ly, _ = Company.objects.get_or_create(
            inn="9141030006",
            defaults={
                "name_ru": "Лоян Чжунчжоу Прецизионные Подшипники",
                "name_cn": "洛阳中轴精密轴承有限公司",
                "country": "CN",
                "address": "Luoyang, Henan, China",
                "verified_at": timezone.now(),
            },
        )
        suppliers_by_key = {
            "textile": cn_supplier,
            "textile_qd": cn_textile_qd,
            "electronics": cn_electronics,
            "machinery": cn_machinery,
            "bearing_ly": cn_bearing_ly,
            "consumer": cn_consumer,
        }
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

        platform_ops, _ = Company.objects.get_or_create(
            inn="0000000001",
            defaults={
                "name_ru": "Оператор платформы SinoRus TradeLite",
                "name_cn": "SinoRus TradeLite 平台运营中心",
                "country": "RU",
                "address": "г. Владимир, ул. Горького, д. 87 (ВлГУ)",
                "verified_at": timezone.now(),
            },
        )

        demo_users = [
            ("buyer_ivan", "Иван Иванов", "buyer", ru_buyer, "ru-RU", False),
            ("supplier_li", "Ли Вэй (Li Wei)", "supplier", cn_supplier, "zh-CN", False),
            ("supplier_zhao", "Чжао Мин (赵明)", "supplier", cn_textile_qd, "zh-CN", False),
            ("supplier_chen", "Чэнь Минь (陈敏)", "supplier", cn_electronics, "zh-CN", False),
            ("supplier_zhang", "Чжан Цян (张强)", "supplier", cn_machinery, "zh-CN", False),
            ("supplier_liu", "Лю Фан (刘芳)", "supplier", cn_bearing_ly, "zh-CN", False),
            ("supplier_wang", "Ван Лэй (王磊)", "supplier", cn_consumer, "zh-CN", False),
            ("logistics_sergey", "Сергей Петров", "logistics", ru_carrier, "ru-RU", False),
            ("customs_elena", "Елена Смирнова", "customs", ru_carrier, "ru-RU", False),
            ("finance_olga", "Ольга Соколова", "finance", ru_buyer, "ru-RU", False),
            ("finance_zhou", "Чжоу Минь (周敏)", "finance", cn_supplier, "zh-CN", False),
            ("admin_yao", "Янь Яо", "admin", platform_ops, "zh-CN", True),
            ("admin_ru", "Дмитрий Морозов", "admin", platform_ops, "ru-RU", True),
        ]
        users = {}
        users_by_name = {}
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
            users.setdefault(rcode, u)
            users_by_name[uname] = u

        # Multi-organization authorization: shared CN export finance (finance_zhou) across all CN suppliers
        finance_zhou = users_by_name.get("finance_zhou")
        if finance_zhou:
            for cn_comp in suppliers_by_key.values():
                UserOrganization.objects.get_or_create(
                    user=finance_zhou,
                    company=cn_comp,
                    defaults={"role": roles["finance"], "is_primary": cn_comp.pk == cn_supplier.pk},
                )

        # Mobile client devices (React Native integration)
        buyer_device, _ = Device.objects.get_or_create(
            push_token="demo-fcm-token-buyer-ivan-001",
            defaults={
                "user": users["buyer"],
                "platform": "android",
                "os_version": "Android 14",
                "app_version": "1.0.0",
            },
        )
        Device.objects.get_or_create(
            push_token="demo-fcm-token-logistics-sergey-002",
            defaults={
                "user": users["logistics"],
                "platform": "android",
                "os_version": "Android 13",
                "app_version": "1.0.0",
            },
        )

        categories_spec = [
            ("CAT-01", "Текстильное сырьё", "纺织原料"),
            ("CAT-02", "Электронные компоненты", "电子元器件"),
            ("CAT-03", "Промышленное оборудование и подшипники", "机械设备与轴承"),
            ("CAT-04", "Автозапчасти и метизы", "汽配与五金"),
            ("CAT-05", "Товары народного потребления", "日用百货"),
        ]
        cats = {}
        for code, nr, nc in categories_spec:
            cats[code], _ = Category.objects.update_or_create(
                code=code, defaults={"name_ru": nr, "name_cn": nc, "parent": None}
            )

        subcategories_spec = [
            ("CAT-01-A", "CAT-01", "Хлопковое волокно", "棉纤维与原棉"),
            ("CAT-01-B", "CAT-01", "Полиэфирная пряжа", "涤纶与工业长丝"),
            ("CAT-02-A", "CAT-02", "Микроконтроллеры и чипы", "微控制器与芯片"),
            ("CAT-02-B", "CAT-02", "Промышленные датчики", "工业传感器与模组"),
            ("CAT-03-A", "CAT-03", "Прецизионные подшипники", "精密滚动轴承"),
            ("CAT-03-B", "CAT-03", "Узлы ЧПУ и приводы", "数控主轴与传动"),
            ("CAT-04-A", "CAT-04", "Тормозные узлы", "商用车制动部件"),
            ("CAT-04-B", "CAT-04", "Высокопрочный крепёж", "高强度紧固件"),
            ("CAT-05-A", "CAT-05", "Термосы и посуда", "保温器皿与杯壶"),
            ("CAT-05-B", "CAT-05", "Малая бытовая техника", "家用小家电"),
        ]
        for scode, pcode, nr, nc in subcategories_spec:
            cats[scode], _ = Category.objects.update_or_create(
                code=scode, defaults={"name_ru": nr, "name_cn": nc, "parent": cats[pcode]}
            )

        products_spec = [
            (
                "5201009000", "CAT-01-A", "textile",
                "Хлопковое волокно, сорт 2", "二级棉纤维",
                "kg", Decimal("500.000"), Decimal("18.50"), "CNY", 7,
                "ISO 9001 · Grade 2",
                "Длина волокна 28–30 мм · Влажность ≤8.5%",
                "纤维长度 28–30mm · 回潮率 ≤8.5%",
                "/static/img/catalog/cotton_grade2.png",
            ),
            (
                "5201001000", "CAT-01-A", "textile",
                "Гребенной длинноволокнистый хлопок (сорт 1)", "精梳长绒棉（一级品）",
                "kg", Decimal("300.000"), Decimal("26.00"), "CNY", 10,
                "OEKO-TEX 100 · Grade 1",
                "Длина волокна 33–36 мм · Засорённость ≤0.8%",
                "纤维长度 33–36mm · 杂质率 ≤0.8%",
                "/static/img/catalog/cotton_combed.png",
            ),
            (
                "5402200000", "CAT-01-B", "textile",
                "Высокопрочная полиэфирная нить 1000D", "高强涤纶工业长丝 1000D",
                "kg", Decimal("1000.000"), Decimal("14.80"), "CNY", 8,
                "ISO 9001 · AA",
                "Прочность ≥7.5 cN/dtex · Для строп и лент",
                "断裂强度 ≥7.5 cN/dtex · 工业织带专用",
                "/static/img/catalog/polyester_1000d.png",
            ),
            (
                "8542319001", "CAT-02-A", "electronics",
                "32-битный промышленный ARM MCU", "32位工业级 ARM MCU 芯片",
                "pcs", Decimal("1000.000"), Decimal("11.50"), "CNY", 12,
                "Industrial · RoHS / CE",
                "-40°C..+85°C · LQFP-64 · 128KB Flash",
                "-40°C~+85°C · LQFP-64 · 128KB Flash",
                "/static/img/catalog/arm_mcu.png",
            ),
            (
                "9025804000", "CAT-02-B", "electronics",
                "Датчик температуры и влажности I2C", "高精度温湿度传感器模组",
                "pcs", Decimal("500.000"), Decimal("19.00"), "CNY", 7,
                "Class A · EAC / RoHS",
                "Точность ±0.2°C / ±2%RH · Защита IP65",
                "精度 ±0.2°C / ±2%RH · IP65 防护",
                "/static/img/catalog/temp_sensor.png",
            ),
            (
                "8536501907", "CAT-02-B", "electronics",
                "Промышленный фотоэлектрический датчик", "工业光电接近开关",
                "pcs", Decimal("300.000"), Decimal("36.00"), "CNY", 9,
                "CE / EAC",
                "DC 10–30V · Дистанция 2 м · Корпус IP67",
                "DC 10–30V · 检测距离 2m · IP67 防水",
                "/static/img/catalog/photo_switch.png",
            ),
            (
                "8482109008", "CAT-03-A", "machinery",
                "Шарикоподшипник радиальный 6205-2RS", "深沟球轴承 6205-2RS",
                "pcs", Decimal("500.000"), Decimal("12.80"), "CNY", 10,
                "P5 · GOST 520",
                "25×52×15 мм · Сталь GCr15 · Уплотнение 2RS",
                "25×52×15mm · 轴承钢 GCr15 · 双面密封",
                "/static/img/catalog/bearing_6205.png",
            ),
            (
                "8482200009", "CAT-03-A", "machinery",
                "Конический роликоподшипник 30206", "圆锥滚子轴承 30206",
                "pcs", Decimal("300.000"), Decimal("24.50"), "CNY", 12,
                "P6 · ISO 355",
                "30×62×17.25 мм · Повышенная радиальная нагрузка",
                "30×62×17.25mm · 重载抗冲击结构",
                "/static/img/catalog/bearing_30206.png",
            ),
            (
                "8466937000", "CAT-03-B", "machinery",
                "Высокоскоростной шпиндель ЧПУ 3.2 кВт", "高速数控电主轴 3.2kW",
                "pcs", Decimal("10.000"), Decimal("1280.00"), "CNY", 15,
                "Grade 1 · CE / EAC",
                "24000 об/мин · Водяное охлаждение · Цанга ER20",
                "24000 RPM · 水冷散热 · ER20 夹头",
                "/static/img/catalog/cnc_spindle.png",
            ),
            (
                "8708309109", "CAT-04-A", "machinery",
                "Керамические тормозные колодки (тягачи)", "陶瓷配方重卡刹车片套装",
                "pcs", Decimal("200.000"), Decimal("145.00"), "CNY", 14,
                "ECE R90 / EAC",
                "Термостойкость до 650°C · Безасбестовые",
                "耐高温 650°C · 无石棉低噪音配方",
                "/static/img/catalog/brake_pads.png",
            ),
            (
                "7318158800", "CAT-04-B", "machinery",
                "Болт шестигранный M12×60 класс 10.9", "10.9级镀锌六角螺栓 M12×60",
                "kg", Decimal("2000.000"), Decimal("9.20"), "CNY", 10,
                "Class 10.9 · DIN 933",
                "Горячее цинкование · Предел прочности ≥1040 МПа",
                "热浸镀锌 · 抗拉强度 ≥1040 MPa",
                "/static/img/catalog/hex_bolt_m12.png",
            ),
            (
                "9617000001", "CAT-05-A", "consumer",
                "Термокружка из стали 316 (500 мл)", "316不锈钢真空保温杯 500ml",
                "pcs", Decimal("1000.000"), Decimal("28.00"), "CNY", 10,
                "Food 316 · EAC",
                "Сохранение тепла 12 ч · Герметичная крышка",
                "12小时长效保温 · 防漏硅胶盖 · 支持定制",
                "/static/img/catalog/thermos_316.png",
            ),
            # Competing multi-enterprise listings for the SAME products (side-by-side supplier comparison)
            (
                "5201009000", "CAT-01-A", "textile_qd",
                "Хлопковое волокно, сорт 2", "二级棉纤维",
                "kg", Decimal("1000.000"), Decimal("17.80"), "CNY", 10,
                "ISO 9001 · Grade 2 (Порт Циндао)",
                "Длина волокна 28–30 мм · Оптовая цена от 1 т",
                "纤维长度 28–30mm · 青岛港直发 · 吨级低价",
                "/static/img/catalog/cotton_grade2.png",
            ),
            (
                "5201009000", "CAT-01-A", "consumer",
                "Хлопковое волокно, сорт 2", "二级棉纤维",
                "kg", Decimal("300.000"), Decimal("19.40"), "CNY", 5,
                "ISO 9001 · Grade 2 (Складской запас)",
                "Быстрая отгрузка за 5 дней · Малый MOQ 300 кг",
                "现货快发 5天交期 · 300kg 小单起订",
                "/static/img/catalog/cotton_grade2.png",
            ),
            (
                "5201001000", "CAT-01-A", "textile_qd",
                "Гребенной длинноволокнистый хлопок (сорт 1)", "精梳长绒棉（一级品）",
                "kg", Decimal("500.000"), Decimal("24.90"), "CNY", 12,
                "OEKO-TEX 100 · Grade 1",
                "Длина волокна 34–36 мм · Экспортная упаковка",
                "纤维长度 34–36mm · 出口防潮真空压缩包",
                "/static/img/catalog/cotton_combed.png",
            ),
            (
                "5201001000", "CAT-01-A", "consumer",
                "Гребенной длинноволокнистый хлопок (сорт 1)", "精梳长绒棉（一级品）",
                "kg", Decimal("200.000"), Decimal("27.20"), "CNY", 6,
                "OEKO-TEX 100 · Express",
                "Малая партия 200 кг · Ускоренная отгрузка",
                "200kg 灵活起订 · 6天加急出货",
                "/static/img/catalog/cotton_combed.png",
            ),
            (
                "8542319001", "CAT-02-A", "machinery",
                "32-битный промышленный ARM MCU", "32位工业级 ARM MCU 芯片",
                "pcs", Decimal("500.000"), Decimal("12.40"), "CNY", 8,
                "Industrial · CE / EAC",
                "-40°C..+85°C · LQFP-64 · Отгрузка со склада в Харбине",
                "-40°C~+85°C · LQFP-64 · 哈尔滨现货 8天发运",
                "/static/img/catalog/arm_mcu.png",
            ),
            (
                "8542319001", "CAT-02-A", "bearing_ly",
                "32-битный промышленный ARM MCU", "32位工业级 ARM MCU 芯片",
                "pcs", Decimal("2000.000"), Decimal("11.10"), "CNY", 15,
                "Industrial · RoHS (Крупный опт)",
                "-40°C..+85°C · Заводская лента 2000 шт.",
                "-40°C~+85°C · 原厂编带 2000片起批底价",
                "/static/img/catalog/arm_mcu.png",
            ),
            (
                "8482109008", "CAT-03-A", "bearing_ly",
                "Шарикоподшипник радиальный 6205-2RS", "深沟球轴承 6205-2RS",
                "pcs", Decimal("1000.000"), Decimal("11.60"), "CNY", 12,
                "P5 · ISO 492 (Завод Лоян)",
                "25×52×15 мм · Сталь GCr15 · Прямая цена завода",
                "25×52×15mm · 洛阳源头厂直供 · 低噪长寿命",
                "/static/img/catalog/bearing_6205.png",
            ),
            (
                "8482109008", "CAT-03-A", "electronics",
                "Шарикоподшипник радиальный 6205-2RS", "深沟球轴承 6205-2RS",
                "pcs", Decimal("200.000"), Decimal("13.50"), "CNY", 6,
                "P6 · EAC (Экспресс-поставка)",
                "25×52×15 мм · Со склада · Отправка за 6 дней",
                "25×52×15mm · 现货速发 · 200件低起订",
                "/static/img/catalog/bearing_6205.png",
            ),
            (
                "9617000001", "CAT-05-A", "textile_qd",
                "Термокружка из стали 316 (500 мл)", "316不锈钢真空保温杯 500ml",
                "pcs", Decimal("1500.000"), Decimal("26.50"), "CNY", 14,
                "Food 316 · OEM",
                "Сохранение тепла 12 ч · Оптовая партия с логотипом",
                "12小时保温 · 支持丝印/激光刻字 · 大货低价",
                "/static/img/catalog/thermos_316.png",
            ),
            (
                "9617000001", "CAT-05-A", "electronics",
                "Термокружка из стали 316 (500 мл)", "316不锈钢真空保温杯 500ml",
                "pcs", Decimal("500.000"), Decimal("30.50"), "CNY", 7,
                "Food 316 · LED-индикатор",
                "Смарт-крышка с датчиком температуры · Быстрая отгрузка",
                "升级智能显温杯盖 · 500件起订 7天发货",
                "/static/img/catalog/thermos_316.png",
            ),
        ]
        for hs, ccode, skey, tru, tcn, u, moq_val, rprice, rcur, ldays, qgrade, sru, scn, purl in products_spec:
            sup = suppliers_by_key[skey]
            existing = Product.objects.filter(supplier_company=sup, hs_code=hs).order_by("id").first()
            if existing:
                existing.supplier_company = sup
                existing.category = cats[ccode]
                existing.title_ru = tru
                existing.title_cn = tcn
                existing.unit = u
                existing.moq = moq_val
                existing.ref_price = rprice
                existing.ref_currency = rcur
                existing.lead_days = ldays
                existing.quality_grade = qgrade
                existing.specs_ru = sru
                existing.specs_cn = scn
                if not existing.photo_url or existing.photo_url.startswith("/static/"):
                    existing.photo_url = purl
                existing.save()
            else:
                Product.objects.create(
                    supplier_company=sup,
                    category=cats[ccode],
                    hs_code=hs,
                    title_ru=tru,
                    title_cn=tcn,
                    unit=u,
                    moq=moq_val,
                    ref_price=rprice,
                    ref_currency=rcur,
                    lead_days=ldays,
                    quality_grade=qgrade,
                    specs_ru=sru,
                    specs_cn=scn,
                    photo_url=purl,
                )

        doc_types_spec = [
            ("INVOICE", "Коммерческий инвойс", "商业发票", True),
            ("PACKING", "Упаковочный лист", "装箱单", True),
            ("CONTRACT", "Внешнеторговый контракт", "外贸合同", True),
            ("CERT_ORIG", "Сертификат происхождения", "原产地证书", True),
        ]
        doc_types = {}
        for code, nr, nc, req in doc_types_spec:
            doc_types[code], _ = DocumentType.objects.get_or_create(
                code=code, defaults={"name_ru": nr, "name_cn": nc, "is_required": req}
            )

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
        order, _ = Order.objects.get_or_create(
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

        # Pre-seeded multi-supplier open RFQs for immediate UC-04 price comparison demo
        demo_compare_rfqs = [
            (
                "RFQ-2026-0501",
                "精梳长绒棉",
                "Гребенной длинноволокнистый хлопок",
                "CAT-01-A",
                Decimal("1500.000"),
                Decimal("300.000"),
                Decimal("1500.000"),
                "kg",
                Decimal("39000.00"),
                "CIF",
                12,
                [
                    ("supplier_li", cn_supplier, Decimal("37500.00"), Decimal("300.000"), 10, "CIF"),
                    ("supplier_wang", cn_consumer, Decimal("35800.00"), Decimal("500.000"), 16, "FOB"),
                    ("supplier_zhang", cn_machinery, Decimal("40200.00"), Decimal("200.000"), 7, "DAP"),
                ],
            ),
            (
                "RFQ-2026-0502",
                "工业控制板 PLC-M4",
                "Промышленный контроллер PLC-M4",
                "CAT-02-B",
                Decimal("80.000"),
                Decimal("20.000"),
                Decimal("80.000"),
                "pcs",
                Decimal("36000.00"),
                "CIF",
                15,
                [
                    ("supplier_chen", cn_electronics, Decimal("35200.00"), Decimal("10.000"), 12, "CIF"),
                    ("supplier_zhang", cn_machinery, Decimal("33600.00"), Decimal("20.000"), 18, "FOB"),
                    ("supplier_wang", cn_consumer, Decimal("38400.00"), Decimal("10.000"), 9, "DDP"),
                ],
            ),
            (
                "RFQ-2026-0503",
                "深沟球轴承 6205-2RS",
                "Шарикоподшипник радиальный 6205-2RS",
                "CAT-03-A",
                Decimal("2000.000"),
                Decimal("500.000"),
                Decimal("2000.000"),
                "pcs",
                Decimal("25000.00"),
                "CIF",
                14,
                [
                    ("supplier_liu", cn_bearing_ly, Decimal("23200.00"), Decimal("1000.000"), 12, "CIF"),
                    ("supplier_zhang", cn_machinery, Decimal("25400.00"), Decimal("500.000"), 9, "DAP"),
                    ("supplier_chen", cn_electronics, Decimal("26800.00"), Decimal("200.000"), 6, "DDP"),
                ],
            ),
            (
                "RFQ-2026-0504",
                "316不锈钢真空保温杯 500ml",
                "Термокружка из стали 316 (500 мл)",
                "CAT-05-A",
                Decimal("1500.000"),
                Decimal("500.000"),
                Decimal("1500.000"),
                "pcs",
                Decimal("42000.00"),
                "FOB",
                12,
                [
                    ("supplier_zhao", cn_textile_qd, Decimal("39600.00"), Decimal("1500.000"), 14, "CIF"),
                    ("supplier_wang", cn_consumer, Decimal("41500.00"), Decimal("1000.000"), 10, "FOB"),
                    ("supplier_chen", cn_electronics, Decimal("44800.00"), Decimal("500.000"), 7, "DDP"),
                ],
            ),
        ]
        for rnum, rtitle, rtrans, rcat, rqty, rmin, rmax, runit, rtarget, rinc, rdays, roffers in demo_compare_rfqs:
            demo_rfq, _ = Request.objects.get_or_create(
                number=rnum,
                defaults={
                    "buyer": users["buyer"],
                    "company": ru_buyer,
                    "title": rtitle,
                    "title_translated": rtrans,
                    "category_code": rcat,
                    "qty": rqty,
                    "qty_min": rmin,
                    "qty_max": rmax,
                    "unit": runit,
                    "target_price": rtarget,
                    "currency": "CNY",
                    "incoterms": rinc,
                    "deadline": today + timedelta(days=rdays),
                    "status": "quoted",
                },
            )
            for sup_uname, sup_comp, oprice, omoq, olead, oinc in roffers:
                Offer.objects.get_or_create(
                    request=demo_rfq,
                    supplier=users_by_name[sup_uname],
                    defaults={
                        "supplier_company": sup_comp,
                        "price": oprice,
                        "currency": "CNY",
                        "moq": omoq,
                        "lead_days": olead,
                        "incoterms": oinc,
                        "valid_until": today + timedelta(days=25),
                        "status": "sent",
                    },
                )

        for idx, scode in enumerate(["RFQ_CONFIRMED", "PRODUCTION", "PACKAGING", "DISPATCHED", "CUSTOMS", "DELIVERED", "SETTLED"]):
            OrderStage.objects.get_or_create(
                order=order,
                stage_code=scode,
                defaults={
                    "planned_date": today + timedelta(days=(idx + 1) * 3),
                    "status": "completed" if idx < 2 else "pending",
                    "actor": users["supplier"] if idx < 2 else None,
                },
            )

        shipment, _ = Shipment.objects.get_or_create(
            number="PL-2026-0917",
            defaults={
                "order": order,
                "carrier": ru_carrier,
                "vehicle_no": "A482MP 33",
                "tracking_no": "CN-RU-20260917",
                "created_by": users["logistics"],
                "status": "in_transit",
            },
        )
        TrackingEvent.objects.get_or_create(
            shipment=shipment,
            status_code="BORDER_CLEARED",
            defaults={
                "location": "МАПП Забайкальск / 满洲里口岸",
                "source": "web",
                "created_by": users["logistics"],
            },
        )

        # Trade documents (including an expiring certificate within 30 days)
        invoice_hash = hashlib.sha256(b"demo-commercial-invoice-TR-2026-0402").hexdigest()
        Document.objects.get_or_create(
            order=order,
            doc_type=doc_types["INVOICE"],
            file_hash=invoice_hash,
            defaults={
                "shipment": shipment,
                "file_url": "/media/trade_docs/demo_invoice_TR-2026-0402.pdf",
                "size_kb": 184,
                "status": "verified",
                "uploaded_by": users["supplier"],
                "verified_by": users["customs"],
                "verified_at": timezone.now(),
            },
        )
        cert_hash = hashlib.sha256(b"demo-cert-origin-TR-2026-0402").hexdigest()
        Document.objects.get_or_create(
            order=order,
            doc_type=doc_types["CERT_ORIG"],
            file_hash=cert_hash,
            defaults={
                "shipment": shipment,
                "file_url": "/media/trade_docs/demo_cert_orig_TR-2026-0402.pdf",
                "size_kb": 240,
                "status": "uploaded",
                "expires_at": today + timedelta(days=15),
                "uploaded_by": users["supplier"],
            },
        )

        # Order incident
        Incident.objects.get_or_create(
            order=order,
            incident_type="packaging_check",
            defaults={
                "reporter": users["logistics"],
                "description": "Требуется дополнительная влагозащитная обмотка паллеты №3 перед переходом МАПП Забайкальск.",
                "status": "open",
            },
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

        thread, _ = MessageThread.objects.get_or_create(
            order=order,
            defaults={"subject": f"Сделка {order.number}"},
        )
        for rcode in ("buyer", "supplier", "logistics", "customs"):
            ThreadParticipant.objects.get_or_create(thread=thread, user=users[rcode])
        if not thread.messages.exists():
            Message.objects.create(
                thread=thread,
                sender=users["supplier"],
                body_original="货物已打包完成，准备发往满洲里口岸。",
                body_translated="Груз упакован и готов к отправке на МАПП Забайкальск.",
                src_lang="zh-CN",
                dst_lang="ru-RU",
            )
        Notification.objects.get_or_create(
            user=users["buyer"],
            order=order,
            ntype="payment_due",
            defaults={
                "title": "Подтвердить оплату по счёту INV-0391",
                "body": "Ожидается подтверждение оплаты на сумму 82 300 CNY.",
            },
        )

        # Audit log & mobile SyncLog demo entries
        AuditLog.objects.get_or_create(
            action="order_created",
            target_model="Order",
            target_id=order.pk,
            defaults={
                "actor": users["buyer"],
                "details": {"order_number": order.number, "amount": "82300.00", "currency": "CNY"},
                "ip_address": "127.0.0.1",
            },
        )
        SyncLog.objects.get_or_create(
            operation_uid=uuid.UUID("11111111-2222-3333-4444-555555555555"),
            defaults={
                "device": buyer_device,
                "user": users["buyer"],
                "entity": "Order",
                "entity_id": order.pk,
                "operation": "upsert",
                "base_version": 1,
                "payload": {"number": order.number, "status": order.status},
                "client_ts": timezone.now(),
                "status": "applied",
            },
        )

        self.stdout.write(self.style.SUCCESS("Demo data seeded successfully across all 23 models (password: TradeLite2026!)."))
