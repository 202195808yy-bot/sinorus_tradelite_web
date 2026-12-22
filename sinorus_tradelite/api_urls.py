"""Unified DRF + JWT API router for Web + Android Kotlin + React Native clients."""
from django.db.models import Q
from django.http import JsonResponse
from django.urls import include, path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.api import (
    DeviceViewSet,
    MeAPIView,
    MobileAuthLoginAPIView,
    MobileOtpRequestAPIView,
    MobileOtpVerifyAPIView,
    SwitchOrganizationAPIView,
    UserOrganizationListAPIView,
)
from admin_panel.api import OfflineSyncAPIView
from catalog.api import ProductViewSet
from comms.api import MessageThreadViewSet, MessageViewSet, NotificationViewSet
from documents.api import DocumentViewSet
from finance.api import (
    Erp1CSyncOrderAPIView,
    Erp1CSyncPaymentAPIView,
    FxRatesAPIView,
    PaymentGatewayWebhookAPIView,
    PaymentViewSet,
)
from logistics.api import ShipmentViewSet
from orders.api import IncidentViewSet, OrderViewSet
from orders.models import Order, OrderStage
from procurement.api import OfferViewSet, RequestViewSet
from procurement.models import Request


def health_check(_request):
    return JsonResponse({"status": "ok", "service": "sinorus-tradelite-web", "version": "1.0.0"})


class DashboardSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        role = user.role_code
        orders_qs = Order.objects.exclude(status__in=["completed", "cancelled"])
        requests_qs = Request.objects.filter(status__in=["open", "quoted"])
        if role in ("buyer", "supplier", "finance"):
            if user.company_id:
                orders_qs = orders_qs.filter(Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id))
                if role == "buyer":
                    requests_qs = requests_qs.filter(company_id=user.company_id)
                elif role == "finance":
                    requests_qs = requests_qs.none()
            else:
                orders_qs = orders_qs.none()
                requests_qs = requests_qs.none()
        stages_qs = OrderStage.objects.filter(
            order__in=orders_qs,
            status__in=["pending", "in_progress", "delayed"],
        )
        active_orders = orders_qs.count()
        open_requests = requests_qs.count()
        pending_stages = stages_qs.count()
        from core.feed import build_deal_events, compute_fm2_metrics

        all_scoped_orders = Order.objects.all()
        if role in ("buyer", "supplier", "finance"):
            if user.company_id:
                all_scoped_orders = all_scoped_orders.filter(
                    Q(buyer_company_id=user.company_id) | Q(supplier_company_id=user.company_id)
                )
            else:
                all_scoped_orders = all_scoped_orders.none()

        fm2 = compute_fm2_metrics(all_scoped_orders, role)
        raw_events = build_deal_events(user, all_scoped_orders, limit=12)
        recent_events = [
            {
                "event_type": e["event_type"],
                "order_id": e["order_id"],
                "order_number": e["order_number"],
                "title_zh": e["title_zh"],
                "title_ru": e["title_ru"],
                "title_en": e["title_en"],
                "actor_name": e["actor_name"],
                "timestamp": e["timestamp"],
            }
            for e in raw_events
        ]

        return Response({
            "attention_required": open_requests + pending_stages,
            "active_orders": active_orders,
            "open_requests": open_requests,
            "pending_stages": pending_stages,
            "pending_payments": str(fm2["pending_payments"]) if fm2["pending_payments"] is not None else None,
            "expiring_docs": fm2["expiring_docs"],
            "overdue_tasks": fm2["overdue_tasks"],
            "recent_events": recent_events,
            "company_id": user.company_id,
            "role_code": role,
        })


router = DefaultRouter()
router.register("devices", DeviceViewSet, basename="api-devices")
router.register("catalog", ProductViewSet, basename="api-catalog")
router.register("rfq", RequestViewSet, basename="api-rfq")
router.register("offers", OfferViewSet, basename="api-offers")
router.register("orders", OrderViewSet, basename="api-orders")
router.register("incidents", IncidentViewSet, basename="api-incidents")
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
    path("auth/otp/request/", MobileOtpRequestAPIView.as_view(), name="api-auth-otp-request"),
    path("auth/otp/verify/", MobileOtpVerifyAPIView.as_view(), name="api-auth-otp-verify"),
    path("token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("me/", MeAPIView.as_view(), name="api-me"),
    path("organizations/", UserOrganizationListAPIView.as_view(), name="api-organizations"),
    path("organizations/switch/", SwitchOrganizationAPIView.as_view(), name="api-organizations-switch"),
    path("sync/", OfflineSyncAPIView.as_view(), name="api-sync"),
    path("sync/batch/", OfflineSyncAPIView.as_view(), name="api-sync-batch"),
    path("fx/rates/", FxRatesAPIView.as_view(), name="api-fx-rates"),
    path("erp/1c/sync-order/", Erp1CSyncOrderAPIView.as_view(), name="api-erp-1c-sync-order"),
    path("erp/1c/sync-payment/", Erp1CSyncPaymentAPIView.as_view(), name="api-erp-1c-sync-payment"),
    path("payments/webhook/", PaymentGatewayWebhookAPIView.as_view(), name="api-payments-webhook"),
    path("", include(router.urls)),
]
