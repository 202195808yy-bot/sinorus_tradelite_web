from rest_framework.response import Response
from rest_framework.views import APIView

from .models import SyncLog


class OfflineSyncAPIView(APIView):
    """Idempotent batch sync endpoint for React Native offline queue (sync_log)."""

    def post(self, request):
        ops = request.data.get("operations", [])
        results = []
        for op in ops:
            uid = op.get("operation_uid")
            if not uid:
                continue
            log, created = SyncLog.objects.get_or_create(
                operation_uid=uid,
                defaults={
                    "user": request.user,
                    "entity": op.get("entity", "unknown"),
                    "entity_id": op.get("entity_id"),
                    "operation": op.get("operation", "INSERT")[:6],
                    "base_version": op.get("base_version"),
                    "payload": op.get("payload", {}),
                    "status": "applied",
                },
            )
            results.append({"operation_uid": str(log.operation_uid), "status": log.status, "duplicate": not created})
        return Response({"synced": len(results), "results": results})
