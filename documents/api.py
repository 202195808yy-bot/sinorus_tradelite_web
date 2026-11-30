from rest_framework import serializers, viewsets
from .models import Document


class DocumentSerializer(serializers.ModelSerializer):
    doc_type_code = serializers.CharField(source="doc_type.code", read_only=True)

    class Meta:
        model = Document
        fields = ("id", "order", "shipment", "doc_type", "doc_type_code", "file_url", "file_hash", "size_kb", "status", "expires_at")


class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.select_related("order", "doc_type")
    serializer_class = DocumentSerializer
