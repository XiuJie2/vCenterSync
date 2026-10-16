import django_filters
from django.db.models import Q

from netbox.filtersets import NetBoxModelFilterSet

from .choices import SyncJobStatusChoices, SyncJobTriggerChoices
from .models import VCenterServer, VCenterSyncJob


class VCenterServerFilterSet(NetBoxModelFilterSet):
    enabled = django_filters.BooleanFilter()

    class Meta:
        model = VCenterServer
        fields = ["id", "name", "host", "enabled"]

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(Q(name__icontains=value) | Q(host__icontains=value) | Q(description__icontains=value))


class VCenterSyncJobFilterSet(NetBoxModelFilterSet):
    status = django_filters.MultipleChoiceFilter(choices=SyncJobStatusChoices.choices)
    trigger = django_filters.MultipleChoiceFilter(choices=SyncJobTriggerChoices.choices)
    dry_run = django_filters.BooleanFilter()

    class Meta:
        model = VCenterSyncJob
        fields = ["id", "status", "trigger", "dry_run"]

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(Q(error__icontains=value) | Q(log__icontains=value))
