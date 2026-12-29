"""Pytest configuration and Python 3.14 compatibility shims for local Django 5.1 test runs."""
import sys
import pytest

if sys.version_info >= (3, 14):
    from django.template.context import BaseContext

    def _py314_base_context_copy(self):
        duplicate = self.__class__.__new__(self.__class__)
        duplicate.__dict__.update(self.__dict__)
        duplicate.dicts = self.dicts[:]
        return duplicate

    BaseContext.__copy__ = _py314_base_context_copy


@pytest.fixture(autouse=True)
def _fast_test_password_hasher(settings):
    """Use fast MD5 password hasher during tests to keep the 69-test suite fast."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
