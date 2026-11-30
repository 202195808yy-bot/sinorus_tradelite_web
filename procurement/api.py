from rest_framework import serializers, viewsets
from .models import Offer, Request


class RequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = Request
        fields = "__all__"
        read_only_fields = ("buyer", "company", "number")


class RequestViewSet(viewsets.ModelViewSet):
    queryset = Request.objects.select_related("buyer", "company").order_by("-created_at")
    serializer_class = RequestSerializer


class OfferSerializer(serializers.ModelSerializer):
    class Meta:
        model = Offer
        fields = "__all__"
        read_only_fields = ("supplier", "supplier_company")


class OfferViewSet(viewsets.ModelViewSet):
    queryset = Offer.objects.select_related("request", "supplier_company").order_by("price")
    serializer_class = OfferSerializer
