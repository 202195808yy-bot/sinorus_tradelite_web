"""Tests for M7 external translation API integration (MyMemory, LibreTranslate, fallback & preview endpoint)."""
import io
import json
from unittest.mock import patch
import pytest
from django.urls import reverse

from accounts.models import Role, User
from comms.translator import translate_trade_message


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_mymemory_provider_and_graceful_fallback(monkeypatch):
    monkeypatch.setenv("TRANSLATION_ENABLED", "True")
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mymemory")
    monkeypatch.setenv("TRANSLATION_FORCE_IN_TEST", "1")

    fake_body = json.dumps({"responseData": {"translatedText": "请尽快安排发货"}}).encode("utf-8")
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(fake_body)):
        res = translate_trade_message("Пожалуйста, организуйте отгрузку как можно скорее", "ru-RU", "zh-CN")
        assert res == "请尽快安排发货"

    # Timeout/network failure gracefully falls back without raising
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        fb = translate_trade_message("Тест", "ru-RU", "zh-CN")
        assert fb == "[Auto ru-RU→zh-CN] Тест"


def test_libretranslate_provider(monkeypatch):
    monkeypatch.setenv("TRANSLATION_ENABLED", "True")
    monkeypatch.setenv("TRANSLATION_PROVIDER", "libretranslate")
    monkeypatch.setenv("TRANSLATION_FORCE_IN_TEST", "1")

    fake_body = json.dumps({"translatedText": "Груз готов к отправке"}).encode("utf-8")
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(fake_body)):
        res = translate_trade_message("货物已准备好发货", "zh-CN", "ru-RU")
        assert res == "Груз готов к отправке"


@pytest.mark.django_db
def test_translate_preview_endpoint(client, monkeypatch):
    role = Role.objects.create(code=Role.Code.BUYER, name_ru="Покупатель", name_cn="采购商")
    user = User.objects.create_user(username="tr_user", password="Password123!", full_name="TR", role=role)
    client.force_login(user)

    monkeypatch.setenv("TRANSLATION_FORCE_IN_TEST", "1")
    fake_body = json.dumps({"responseData": {"translatedText": "Добро пожаловать"}}).encode("utf-8")
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(fake_body)):
        resp = client.post(
            reverse("comms:translate_preview"),
            {"text": "欢迎合作", "src_lang": "zh-CN", "dst_lang": "ru-RU"},
        )
        assert resp.status_code == 200
        assert resp.json()["translated"] == "Добро пожаловать"
