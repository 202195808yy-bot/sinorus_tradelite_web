from django.utils import translation
from .i18n import DJANGO_LANG_MAP, get_active_lang


class TradeliteLocaleMiddleware:
    """Activate Django translation (ru / zh-hans / en) matching the user's selected UI language."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ui_lang = get_active_lang(request)
        dj_lang = DJANGO_LANG_MAP.get(ui_lang, "ru")
        translation.activate(dj_lang)
        request.LANGUAGE_CODE = dj_lang
        response = self.get_response(request)
        translation.deactivate()
        return response
