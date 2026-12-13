from django.urls import path
from . import views

app_name = "core"

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("search/", views.GlobalSearchView.as_view(), name="search"),
    path("lang/", views.SwitchLanguageView.as_view(), name="switch_language"),
    path("health/", views.HealthCheckView.as_view(), name="health"),
]
