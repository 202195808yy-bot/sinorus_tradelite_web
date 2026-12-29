"""RU<->ZH translation service for M7 Deal Chat (FR-036).

Supports:
- Instant trade glossary exact matches (zero latency)
- MyMemory public REST API (default, works out of the box without API key)
- LibreTranslate (self-hosted or cloud via TRANSLATION_API_URL / TRANSLATION_API_KEY)
- DeepL API (via TRANSLATION_API_KEY)
- Graceful offline/timeout fallback so chat messages never fail to send.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

TRADE_TEMPLATES = [
    {
        "code": "packing_list",
        "label_ru": "Упаковочный лист",
        "label_cn": "装箱单确认",
        "ru": "Просим подтвердить упаковочный лист и вес нетто/брутто перед отгрузкой.",
        "cn": "请发运前确认装箱单及净重/毛重数据。",
    },
    {
        "code": "dispatched",
        "label_ru": "Отгрузка",
        "label_cn": "已发运通知",
        "ru": "Груз загружен и отправлен со склада в Харбине, трек-номер обновлён.",
        "cn": "货物已在哈尔滨仓装车发运，运单号已更新。",
    },
    {
        "code": "customs_ok",
        "label_ru": "Выпуск таможни",
        "label_cn": "清关放行通知",
        "ru": "Таможенное оформление на пункте пропуска Маньчжурия завершено, груз выпущен.",
        "cn": "满洲里口岸报关清关已完成，海关已放行。",
    },
    {
        "code": "payment_slip",
        "label_ru": "Платёжка",
        "label_cn": "催付/水单确认",
        "ru": "Просим направить платёжное поручение (SWIFT/CNAPS) для сверки оплаты.",
        "cn": "请发送银行付款水单（SWIFT/CNAPS）以便财务核销。",
    },
    {
        "code": "delivered_ok",
        "label_ru": "Приёмка груза",
        "label_cn": "签收无误",
        "ru": "Груз получен в полном объёме, замечаний по качеству и упаковке нет.",
        "cn": "货物已全数签收，品质与包装核验无误。",
    },
]

_PRODUCT_GLOSSARY = [
    ("Хлопковое волокно, сорт 2", "二级棉纤维"),
    ("Хлопковое волокно", "棉纤维"),
    ("Стакан (кружка)", "水杯"),
    # Mobile chat quick phrases (instant zero-latency RU<->ZH)
    ("Груз загружен и отгружен", "货物已装车发运"),
    ("Груз упакован и отгружен", "货物已打包发运"),
    ("Проверьте инвойс и упаковочный лист", "请核对商业发票和装箱单"),
    ("Просим загрузить инвойс и упаковочный лист", "请补传商业发票和装箱单"),
    ("Уточните статус отгрузки, пожалуйста", "请确认当前发运进度"),
    ("Платёжное поручение отправлено, просим проверить", "付款水单已提交，请查账确认"),
    ("Груз получен, претензий нет", "货物已签收无误"),
    ("Груз на границе, идёт таможня", "货已到达口岸，正在清关"),
    ("Оплата получена, спасибо", "已收到款项，感谢合作"),
    ("Документы проверены и приняты", "单证已核验通过"),
    ("Просим догрузить недостающие документы", "请补传缺失的必传单证"),
    ("Таможенное оформление завершено", "口岸清关已放行"),
    ("Недостающие документы загружены", "缺失单证已补传，请查收"),
    ("Трек-номер и этап отгрузки обновлены", "运单号及发运状态已更新"),
]

_RU_TO_CN = {t["ru"]: t["cn"] for t in TRADE_TEMPLATES}
_CN_TO_RU = {t["cn"]: t["ru"] for t in TRADE_TEMPLATES}
for _ru, _cn in _PRODUCT_GLOSSARY:
    _RU_TO_CN[_ru] = _cn
    _CN_TO_RU[_cn] = _ru


def _norm_lang(code: str, for_provider: str = "mymemory") -> str:
    c = (code or "ru-RU").strip().lower()
    if c.startswith("zh"):
        if for_provider == "deepl":
            return "ZH"
        if for_provider == "libretranslate":
            return "zh"
        return "zh-CN"
    if c.startswith("en"):
        return "EN" if for_provider == "deepl" else "en"
    return "RU" if for_provider == "deepl" else "ru"


def _call_google_gtx(text: str, src_lang: str, dst_lang: str, timeout: float) -> str | None:
    sl = _norm_lang(src_lang, "mymemory")
    tl = _norm_lang(dst_lang, "mymemory")
    params = urllib.parse.urlencode({"client": "gtx", "sl": sl, "tl": tl, "dt": "t", "q": text[:1000]})
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (SinoRus-TradeLite/1.0)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list) and data and isinstance(data[0], list):
        parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and isinstance(seg[0], str)]
        joined = "".join(parts).strip()
        if joined:
            return joined
    return None


def _call_mymemory(text: str, src_lang: str, dst_lang: str, timeout: float) -> str | None:
    pair = f"{_norm_lang(src_lang, 'mymemory')}|{_norm_lang(dst_lang, 'mymemory')}"
    params = {"q": text[:500], "langpair": pair}
    email = os.getenv("TRANSLATION_CONTACT_EMAIL", "").strip()
    if email:
        params["de"] = email
    url = f"https://api.mymemory.translated.net/get?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "SinoRus-TradeLite/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    translated = (data.get("responseData") or {}).get("translatedText")
    if translated and isinstance(translated, str):
        cleaned = translated.strip()
        if cleaned and "MYMEMORY WARNING" not in cleaned.upper():
            return cleaned
    return None


def _call_libretranslate(text: str, src_lang: str, dst_lang: str, timeout: float) -> str | None:
    url = (os.getenv("TRANSLATION_API_URL") or "").strip() or "https://libretranslate.com/translate"
    payload = {
        "q": text,
        "source": _norm_lang(src_lang, "libretranslate"),
        "target": _norm_lang(dst_lang, "libretranslate"),
        "format": "text",
    }
    api_key = os.getenv("TRANSLATION_API_KEY", "").strip()
    if api_key:
        payload["api_key"] = api_key
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "SinoRus-TradeLite/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    translated = data.get("translatedText")
    return translated.strip() if isinstance(translated, str) and translated.strip() else None


def _call_deepl(text: str, src_lang: str, dst_lang: str, timeout: float) -> str | None:
    api_key = os.getenv("TRANSLATION_API_KEY", "").strip()
    if not api_key:
        return None
    default_url = (
        "https://api-free.deepl.com/v2/translate" if api_key.endswith(":fx") else "https://api.deepl.com/v2/translate"
    )
    base_url = (os.getenv("TRANSLATION_API_URL") or "").strip() or default_url
    form_data = urllib.parse.urlencode(
        {
            "text": text,
            "source_lang": _norm_lang(src_lang, "deepl"),
            "target_lang": _norm_lang(dst_lang, "deepl"),
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        base_url,
        data=form_data,
        headers={
            "Authorization": f"DeepL-Auth-Key {api_key}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = data.get("translations") or []
    if items and items[0].get("text"):
        return items[0]["text"].strip()
    return None


def translate_trade_message(text: str, src_lang: str, dst_lang: str) -> str:
    """Translate message RU<->ZH using glossary first, then configured external API with automatic fallback."""
    clean = (text or "").strip()
    if not clean:
        return ""
    if _norm_lang(src_lang) == _norm_lang(dst_lang):
        return clean

    # 1. Exact glossary match
    if src_lang.lower().startswith("ru") and dst_lang.lower().startswith("zh") and clean in _RU_TO_CN:
        return _RU_TO_CN[clean]
    if src_lang.lower().startswith("zh") and dst_lang.lower().startswith("ru") and clean in _CN_TO_RU:
        return _CN_TO_RU[clean]

    # 2. Skip live HTTP calls during pytest unless explicitly forced
    enabled = os.getenv("TRANSLATION_ENABLED", "True").lower() == "true"
    in_pytest = bool(os.getenv("PYTEST_CURRENT_TEST"))
    provider = os.getenv("TRANSLATION_PROVIDER", "google").strip().lower()
    if not enabled or provider == "mock" or (in_pytest and os.getenv("TRANSLATION_FORCE_IN_TEST") != "1"):
        return f"[Auto {src_lang}→{dst_lang}] {clean}"

    timeout = float(os.getenv("TRANSLATION_TIMEOUT", "6.0"))
    if provider == "libretranslate":
        chain = (_call_libretranslate, _call_google_gtx, _call_mymemory)
    elif provider == "deepl":
        chain = (_call_deepl, _call_google_gtx, _call_mymemory)
    elif provider == "mymemory":
        chain = (_call_mymemory, _call_google_gtx)
    else:
        chain = (_call_google_gtx, _call_mymemory)

    for fn in chain:
        try:
            translated = fn(clean, src_lang, dst_lang, timeout)
            if translated and translated != clean:
                return translated
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            continue

    return f"[Auto {src_lang}→{dst_lang}] {clean}"
