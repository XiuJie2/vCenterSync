from rest_framework import serializers

from netbox.api.serializers import NetBoxModelSerializer

from vcenter_sync_plugin.models import VCenterServer, VCenterSyncJob


class VCenterServerSerializer(NetBoxModelSerializer):
    url = serializers.HyperlinkedIdentityField(
        view_name="plugins-api:vcenter_sync_plugin-api:vcenterserver-detail",
    )
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    class Meta:
        model = VCenterServer
        fields = [
            "id", "url", "display", "name", "description", "host", "port", "username", "password",
            "validate_tls", "enabled", "site", "host_role", "host_name_template", "permitted_subnets",
            "extra_options", "last_sync", "last_sync_status", "tags", "custom_fields", "created",
            "last_updated",
        ]
        brief_fields = ("id", "url", "display", "name")


class VCenterSyncJobSerializer(NetBoxModelSerializer):
    url = serializers.HyperlinkedIdentityField(
        view_name="plugins-api:vcenter_sync_plugin-api:vcentersyncjob-detail",
    )
    duration = serializers.FloatField(read_only=True)

    class Meta:
        model = VCenterSyncJob
        fields = [
            "id", "url", "display", "status", "trigger", "triggered_by", "dry_run", "start_time",
            "end_time", "duration", "servers", "exit_code", "error", "summary", "log", "created",
            "last_updated",
        ]
        read_only_fields = fields
        brief_fields = ("id", "url", "display", "status")
