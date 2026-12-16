import hashlib
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Document, DocumentType


class DocumentSerializer(serializers.ModelSerializer):
    doc_type_code = serializers.CharField(source="doc_type.code", read_only=True)
    type_code = serializers.CharField(source="doc_type.code", read_only=True)
    type_name_ru = serializers.CharField(source="doc_type.name_ru", read_only=True)
    type_name_cn = serializers.CharField(source="doc_type.name_cn", read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)

    class Meta:
        model = Document
        fields = (
            "id", "order", "order_number", "shipment",
            "doc_type", "doc_type_code", "type_code", "type_name_ru", "type_name_cn",
            "file_url", "file_hash", "size_kb", "status", "expires_at",
        )


class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.select_related("order", "doc_type").order_by("-uploaded_at")
    serializer_class = DocumentSerializer

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)

    @action(detail=False, methods=["post"])
    def upload(self, request):
        order_id = request.data.get("order") or 1
        doc_type_id = request.data.get("doc_type") or request.data.get("type")
        doc_type = DocumentType.objects.filter(id=doc_type_id).first() or DocumentType.objects.first()
        file_url = request.data.get("file_url") or "s3://tradelite/upload.pdf"
        file_hash = request.data.get("file_hash") or hashlib.sha256(file_url.encode()).hexdigest()
        doc = Document.objects.create(
            order_id=order_id,
            doc_type=doc_type,
            file_url=file_url,
            file_hash=file_hash,
            size_kb=int(request.data.get("size_kb") or 512),
            status=request.data.get("status") or "uploaded",
            uploaded_by=request.user,
        )
        return Response(DocumentSerializer(doc).data, status=status.HTTP_201_CREATED)
