"""SinoRus TradeLite Django project package.

Importing ``celery_app`` here ensures ``@shared_task`` binds to the configured
Celery application whenever Django starts (N5 worker & N4 web server).
"""
from .celery import app as celery_app

__all__ = ("celery_app",)
