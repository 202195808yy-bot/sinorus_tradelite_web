from django.urls import path
from . import views

app_name = "logistics"

urlpatterns = [
    path("shipments/", views.ShipmentListView.as_view(), name="list"),
    path("shipments/create/", views.ShipmentCreateView.as_view(), name="create"),
    path("shipments/<int:pk>/", views.ShipmentDetailView.as_view(), name="detail"),
]
