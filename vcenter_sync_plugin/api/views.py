from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from netbox.api.viewsets import BaseViewSet, NetBoxModelViewSet

from vcenter_sync_plugin.filtersets import VCenterServerFilterSet, VCenterSyncJobFilterSet
from vcenter_sync_plugin.models import VCenterServer, VCenterSyncJob
from vcenter_sync_plugin.tasks import SyncAlreadyRunning, start_sync

from .serializers import VCenterServerSerializer, VCenterSyncJobSerializer


class VCenterServerViewSet(NetBoxModelViewSet):
    queryset = VCenterServer.objects.select_related("site")
    serializer_class = VCenterServerSerializer
    filterset_class = VCenterServerFilterSet


class VCenterSyncJobViewSet(BaseViewSet, ReadOnlyModelViewSet):
    queryset = VCenterSyncJob.objects.select_related("triggered_by")
    serializer_class = VCenterSyncJobSerializer
    filterset_class = VCenterSyncJobFilterSet

    @action(detail=False, methods=["post"], url_path="trigger")
    def trigger(self, request):
        """POST /api/plugins/vcenter-sync/jobs/trigger/ {"dry_run": false} starts a sync."""
        if not request.user.has_perm("vcenter_sync_plugin.add_vcentersyncjob"):
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        dry_run = str(request.data.get("dry_run", "")).lower() in ("1", "true", "yes")
        try:
            job = start_sync("api", user=request.user, dry_run=dry_run)
        except SyncAlreadyRunning as exc:
            return Response({"detail": str(exc), "job_id": exc.job.pk}, status=status.HTTP_409_CONFLICT)
        serializer = self.get_serializer(job)
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)
