from django.urls import path
from . import views

app_name = "finance"

urlpatterns = [
    path("analytics/", views.AnalyticsView.as_view(), name="analytics"),
    path("payments/", views.PaymentListView.as_view(), name="payments"),
    path("reconciliation/<int:pk>/", views.ReconciliationView.as_view(), name="reconciliation"),
    path("invoice/<int:pk>/", views.InvoicePrintView.as_view(), name="invoice_print"),
]
