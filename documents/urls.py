from django.urls import path
from . import views

app_name = "documents"

urlpatterns = [
    path("order/<int:pk>/", views.DocumentChecklistView.as_view(), name="checklist"),
    path("order/<int:pk>/upload/", views.DocumentUploadView.as_view(), name="upload"),
]
