from django.urls import path
from . import views

app_name = "procurement"

urlpatterns = [
    path("", views.RFQListView.as_view(), name="list"),
    path("create/", views.RFQCreateView.as_view(), name="create"),
    path("<int:pk>/offers/", views.OfferCompareView.as_view(), name="offers"),
    path("<int:pk>/cancel/", views.RFQCancelView.as_view(), name="cancel"),
]
