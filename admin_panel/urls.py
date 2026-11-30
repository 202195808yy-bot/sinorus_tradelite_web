from django.urls import path
from . import views

app_name = "admin_panel"

urlpatterns = [
    path("users/", views.UsersAdminView.as_view(), name="users"),
    path("dictionaries/", views.DictionariesAuditView.as_view(), name="dictionaries"),
]
