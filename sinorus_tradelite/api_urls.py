"""Unified DRF + JWT API router for Web + Android Kotlin + React Native clients."""
from django.http import JsonResponse
from django.urls import include, path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.api import DeviceViewSet, MeAPIView, MobileAuthLoginAPIView
from admin_panel.api import OfflineSyncAPIView
from catalog.api import ProductViewSet
from comms.api import MessageThreadViewSet, MessageViewSet, NotificationViewSet
from documents.api import DocumentViewSet
from finance.api import PaymentViewSet
from logistics.api import ShipmentViewSet
from orders.api import OrderViewSet
from orders.models import Order, OrderStage
from procurement.api import OfferViewSet, RequestViewSet
from procurement.models import Request


def health_check(_request):
    return JsonResponse({"status": "ok", "service": "sinorus-tradelite-web", "version": "1.0.0"})


class DashboardSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        active_orders = Order.objects.exclude(status__in=["completed", "cancelled"]).count()
        open_requests = Request.objects.filter(status__in=["open", "quoted"]).count()
        pending_stages = OrderStage.objects.filter(status__in=["pending", "in_progress", "delayed"]).count()
        return Response({
            "attention_required": open_requests + pending_stages,
            "active_orders": active_orders,
            "open_requests": open_requests,
            "pending_stages": pending_stages,
        })


router = DefaultRouter()
router.register("devices", DeviceViewSet, basename="api-devices")
router.register("catalog", ProductViewSet, basename="api-catalog")
router.register("rfq", RequestViewSet, basename="api-rfq")
router.register("offers", OfferViewSet, basename="api-offers")
router.register("orders", OrderViewSet, basename="api-orders")
router.register("shipments", ShipmentViewSet, basename="api-shipments")
router.register("documents", DocumentViewSet, basename="api-documents")
router.register("threads", MessageThreadViewSet, basename="api-threads")
router.register("messages", MessageViewSet, basename="api-messages")
router.register("notifications", NotificationViewSet, basename="api-notifications")
router.register("payments", PaymentViewSet, basename="api-payments")

urlpatterns = [
    path("health/", health_check, name="api-health"),
    path("dashboard/", DashboardSummaryAPIView.as_view(), name="api-dashboard"),
    path("auth/login/", MobileAuthLoginAPIView.as_view(), name="api-auth-login"),
    path("token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("me/", MeAPIView.as_view(), name="api-me"),
    path("sync/", OfflineSyncAPIView.as_view(), name="api-sync"),
    path("sync/batch/", OfflineSyncAPIView.as_view(), name="api-sync-batch"),
    path("", include(router.urls)),
]
