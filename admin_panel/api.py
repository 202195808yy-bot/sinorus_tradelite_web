from rest_framework.response import Response
from rest_framework.views import APIView

from .models import SyncLog


class OfflineSyncAPIView(APIView):
    """Idempotent batch sync endpoint compatible with both React Native (snake_case) and Android Kotlin (camelCase)."""

    def post(self, request):
        ops = request.data.get("operations", [])
        results = []
        applied_uids = []
        conflict_uids = []

        for op in ops:
            uid = op.get("operation_uid") or op.get("operationUid")
            if not uid:
                continue
            payload = op.get("payload")
            if payload is None:
                payload = {
                    "orderNumber": op.get("orderNumber", ""),
                    "summary": op.get("summary", ""),
                    "clientTsIso": op.get("clientTsIso", ""),
                }
            log, created = SyncLog.objects.get_or_create(
                operation_uid=uid,
                defaults={
                    "user": request.user,
                    "entity": op.get("entity", "unknown"),
                    "entity_id": op.get("entity_id"),
                    "operation": (op.get("operation") or "INSERT")[:6],
                    "base_version": op.get("base_version"),
                    "payload": payload,
                    "status": "applied",
                },
            )
            uid_str = str(log.operation_uid)
            if log.status == "conflict":
                conflict_uids.append(uid_str)
            else:
                applied_uids.append(uid_str)
            results.append({"operation_uid": uid_str, "status": log.status, "duplicate": not created})

        return Response(
            {
                "synced": len(results),
                "results": results,
                "appliedUids": applied_uids,
                "conflictUids": conflict_uids,
            }
        )
