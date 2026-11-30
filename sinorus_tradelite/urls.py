"""Root URL configuration mapping all 24 Web pages (P-01..P-24) and /api/v1/."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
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
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler403 = "core.views.error_403"
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
