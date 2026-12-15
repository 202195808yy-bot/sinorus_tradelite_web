from .models import DocumentType

# Real-world Russia–China B2B customs document responsibility matrix:
# - CONTRACT (外贸合同): Supplier drafts, Buyer countersigns & uploads signed copy
# - INVOICE (商业发票): Exporter (Supplier) issues
# - PACKING (装箱单): Exporter (Supplier) or Logistics carrier issues
# - CERT_ORIG (原产地证书): Exporter (Supplier) obtains from CCPIT / Customs
DOC_TYPE_UPLOAD_ROLES = {
    "CONTRACT": ("supplier", "buyer"),
    "INVOICE": ("supplier",),
    "PACKING": ("supplier", "logistics"),
    "CERT_ORIG": ("supplier",),
}

DEFAULT_UPLOAD_ROLES = ("buyer", "supplier", "logistics")

DOC_TYPE_OWNER_LABELS = {
    "CONTRACT": {
        "ru": "Поставщик / Покупатель",
        "zh-hans": "供应商 / 采购商",
        "en": "Supplier / Buyer",
    },
    "INVOICE": {
        "ru": "Поставщик",
        "zh-hans": "供应商",
        "en": "Supplier",
    },
    "PACKING": {
        "ru": "Поставщик / Логистика",
        "zh-hans": "供应商 / 物流商",
        "en": "Supplier / Logistics",
    },
    "CERT_ORIG": {
        "ru": "Поставщик",
        "zh-hans": "供应商",
        "en": "Supplier",
    },
}

ROLE_UPLOAD_HINTS = {
    "buyer": {
        "ru": "Покупатель загружает подписанный внешнеторговый контракт (CONTRACT). Инвойс, упаковочный лист и сертификат происхождения загружают поставщик и логистический партнёр.",
        "zh-hans": "采购商负责上传双方签章的外贸合同回签件（CONTRACT）；商业发票、装箱单与原产地证书由供应商或物流服务商上传。",
        "en": "Buyer uploads the countersigned trade contract (CONTRACT). Commercial invoice, packing list, and certificate of origin are uploaded by the supplier or logistics partner.",
    },
    "supplier": {
        "ru": "Поставщик отвечает за экспортный комплект: контракт (CONTRACT), коммерческий инвойс (INVOICE), упаковочный лист (PACKING) и сертификат происхождения (CERT_ORIG).",
        "zh-hans": "供应商负责上传出口单证套件：外贸合同（CONTRACT）、商业发票（INVOICE）、装箱单（PACKING）及原产地证书（CERT_ORIG）。",
        "en": "Supplier uploads the export document set: contract (CONTRACT), commercial invoice (INVOICE), packing list (PACKING), and certificate of origin (CERT_ORIG).",
    },
    "logistics": {
        "ru": "Логистический партнёр загружает товаросопроводительный упаковочный лист (PACKING) по фактической отгрузке.",
        "zh-hans": "物流服务商负责上传随货装箱单（PACKING）等物流单证；合同、商业发票与原产地证书由买卖双方提供。",
        "en": "Logistics partner uploads the shipping packing list (PACKING); contract, invoice, and certificate of origin are provided by the trade parties.",
    },
}


def can_role_upload_doc_type(role_code: str, doc_type_code: str) -> bool:
    if role_code not in ("buyer", "supplier", "logistics"):
        return False
    allowed = DOC_TYPE_UPLOAD_ROLES.get(doc_type_code, DEFAULT_UPLOAD_ROLES)
    return role_code in allowed


def allowed_doc_types_for_role(role_code: str):
    if role_code not in ("buyer", "supplier", "logistics"):
        return DocumentType.objects.none()
    allowed_ids = [
        dt.id
        for dt in DocumentType.objects.all().order_by("code")
        if can_role_upload_doc_type(role_code, dt.code)
    ]
    return DocumentType.objects.filter(id__in=allowed_ids).order_by("code")


def owner_label_for_doc_type(doc_type_code: str, lang: str = "ru") -> str:
    labels = DOC_TYPE_OWNER_LABELS.get(doc_type_code)
    if not labels:
        return {"ru": "Стороны сделки", "zh-hans": "交易相关方", "en": "Trade parties"}.get(lang, "Стороны сделки")
    return labels.get(lang) or labels["ru"]


def upload_hint_for_role(role_code: str, lang: str = "ru") -> str:
    hints = ROLE_UPLOAD_HINTS.get(role_code)
    if not hints:
        return ""
    return hints.get(lang) or hints["ru"]
