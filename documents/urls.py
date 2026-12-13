from django.urls import path
from . import views

app_name = "documents"

urlpatterns = [
    path("", views.DocumentListView.as_view(), name="list"),
    path("order/<int:pk>/", views.DocumentChecklistView.as_view(), name="checklist"),
    path("order/<int:pk>/upload/", views.DocumentUploadView.as_view(), name="upload"),
    path("<int:pk>/download/", views.DocumentDownloadView.as_view(), name="download"),
    path("<int:pk>/delete/", views.DocumentDeleteView.as_view(), name="delete"),
]
