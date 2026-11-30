from django.urls import path
from comms.views import DealChatView
from documents.views import DocumentChecklistView, DocumentUploadView
from . import views

app_name = "orders"

urlpatterns = [
    path("", views.OrderListView.as_view(), name="list"),
    path("<int:pk>/", views.OrderDetailView.as_view(), name="detail"),
    path("<int:pk>/incidents/", views.IncidentView.as_view(), name="incidents"),
    # Stage 2 canonical order-nested routes (P-16, P-17, P-18)
    path("<int:pk>/documents/", DocumentChecklistView.as_view(), name="documents"),
    path("<int:pk>/documents/upload/", DocumentUploadView.as_view(), name="documents_upload"),
    path("<int:pk>/chat/", DealChatView.as_view(), name="chat"),
]
