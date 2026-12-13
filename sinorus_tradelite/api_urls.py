"""Unified DRF + JWT API router for React Native mobile client (Task #3)."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.api import DeviceViewSet, MeAPIView, MobileAuthLoginAPIView
from admin_panel.api import OfflineSyncAPIView
from catalog.api import ProductViewSet
from comms.api import MessageViewSet, NotificationViewSet
from documents.api import DocumentViewSet
from finance.api import PaymentViewSet
from logistics.api import ShipmentViewSet
from orders.api import OrderViewSet
from procurement.api import OfferViewSet, RequestViewSet

router = DefaultRouter()
router.register("devices", DeviceViewSet, basename="api-devices")
router.register("catalog", ProductViewSet, basename="api-catalog")
router.register("rfq", RequestViewSet, basename="api-rfq")
router.register("offers", OfferViewSet, basename="api-offers")
router.register("orders", OrderViewSet, basename="api-orders")
router.register("shipments", ShipmentViewSet, basename="api-shipments")
router.register("documents", DocumentViewSet, basename="api-documents")
router.register("messages", MessageViewSet, basename="api-messages")
router.register("notifications", NotificationViewSet, basename="api-notifications")
router.register("payments", PaymentViewSet, basename="api-payments")

urlpatterns = [
    path("auth/login/", MobileAuthLoginAPIView.as_view(), name="api-auth-login"),
    path("token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("me/", MeAPIView.as_view(), name="api-me"),
    path("sync/", OfflineSyncAPIView.as_view(), name="api-sync"),
    path("sync/batch/", OfflineSyncAPIView.as_view(), name="api-sync-batch"),
    path("", include(router.urls)),
]
