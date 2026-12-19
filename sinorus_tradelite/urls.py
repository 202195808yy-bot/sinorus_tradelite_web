"""Root URL configuration mapping all 24 Web pages (P-01..P-24) and /api/v1/."""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve as static_serve

from catalog.views import UploadedImageServeView

admin.site.site_header = "SinoRus TradeLite — Администрирование / 后台管理"
admin.site.site_title = "SinoRus TradeLite Admin"
admin.site.index_title = "Управление данными платформы / 平台数据模型总览"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("django-admin/", RedirectView.as_view(url="/admin/", permanent=False)),
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("catalog/", include("catalog.urls")),
    path("rfq/", include("procurement.urls")),
    path("orders/", include("orders.urls")),
    path("logistics/", include("logistics.urls")),
    path("documents/", include("documents.urls")),
    path("comms/", include("comms.urls")),
    path("finance/", include("finance.urls")),
    path("admin-panel/", include("admin_panel.urls")),
    path("api/v1/", include("sinorus_tradelite.api_urls")),
    path("media/db/<uuid:pk>/", UploadedImageServeView.as_view(), name="catalog_media_db"),
    re_path(r"^media/(?P<path>.*)$", static_serve, {"document_root": settings.MEDIA_ROOT}),
]

handler403 = "core.views.error_403"
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
