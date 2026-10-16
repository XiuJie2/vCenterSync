"""Numbers shown on the Dashboard, read from the objects the sync tagged."""

import re
from collections import Counter, defaultdict
from urllib.parse import urlencode

from django.urls import reverse
from django.utils import timezone

from .choices import SyncJobStatusChoices
from .management.commands.run_vcenter_scheduled_syncs import INTERVALS

_CHANGE_LINE = re.compile(r"^\S+ \S+ - INFO: (?P<message>.*)$")
_HISTORY_SIZE = 30


def _list_url(view_name, **filters):
    return f"{reverse(view_name)}?{urlencode(filters)}"


def inventory(settings):
    """Clusters, hosts and VMs carrying the sync tag, plus orphan counts."""
    from dcim.models import Device
    from extras.models import Tag
    from ipam.models import IPAddress
    from virtualization.models import Cluster, VirtualMachine, VMInterface

    tag = Tag.objects.filter(name=settings.primary_tag).first()
    orphan_tag = Tag.objects.filter(name=f"{settings.primary_tag}: Orphaned").first()
    if tag is None:
        return {"tag": None}

    vms = list(VirtualMachine.objects.filter(tags=tag).select_related("cluster", "platform"))
    hosts = list(
        Device.objects.filter(tags=tag).select_related("cluster", "rack", "role", "primary_ip4").order_by("name")
    )
    clusters = list(Cluster.objects.filter(tags=tag).select_related("type").order_by("name"))

    per_cluster = defaultdict(lambda: {"vms": 0, "active": 0, "vcpus": 0, "memory": 0, "disk": 0})
    for vm in vms:
        row = per_cluster[vm.cluster_id]
        row["vms"] += 1
        if vm.status == "active":
            row["active"] += 1
            row["vcpus"] += float(vm.vcpus or 0)
            row["memory"] += vm.memory or 0
            row["disk"] += vm.disk or 0
    hosts_per_cluster = Counter(h.cluster_id for h in hosts)
    cluster_rows = []
    for cluster in clusters:
        row = per_cluster[cluster.pk]
        cluster_rows.append({
            "cluster": cluster,
            "hosts": hosts_per_cluster[cluster.pk],
            **row,
            "memory_gb": row["memory"] / 1000,
            "disk_tb": row["disk"] / 1_000_000,
            "hosts_url": _list_url("dcim:device_list", cluster_id=cluster.pk, tag=tag.slug),
            "vms_url": _list_url("virtualization:virtualmachine_list", cluster_id=cluster.pk, tag=tag.slug),
        })
    totals = {
        key: sum(r[key] for r in cluster_rows) for key in ("hosts", "vms", "active", "vcpus", "memory_gb", "disk_tb")
    }

    active = sum(1 for vm in vms if vm.status == "active")
    platforms = Counter(vm.platform.name if vm.platform else "未知" for vm in vms).most_common(8)

    orphans = []
    if orphan_tag is not None:
        for label, model, view_name in (
            ("叢集", Cluster, "virtualization:cluster_list"),
            ("主機", Device, "dcim:device_list"),
            ("虛擬機", VirtualMachine, "virtualization:virtualmachine_list"),
            ("VM 網卡", VMInterface, "virtualization:vminterface_list"),
            ("IP 位址", IPAddress, "ipam:ipaddress_list"),
        ):
            count = model.objects.filter(tags=orphan_tag).count()
            if count:
                orphans.append({"label": label, "count": count, "url": _list_url(view_name, tag=orphan_tag.slug)})

    return {
        "tag": tag,
        "clusters": cluster_rows,
        "totals": totals,
        "hosts": hosts,
        "vm_total": len(vms),
        "vm_active": active,
        "vm_other": len(vms) - active,
        "platforms": [{"name": name, "count": count, "percent": round(count * 100 / len(vms))} for name, count in platforms],
        "orphans": orphans,
        "orphan_total": sum(o["count"] for o in orphans),
        "orphan_tag": orphan_tag,
        "urls": {
            "clusters": _list_url("virtualization:cluster_list", tag=tag.slug),
            "hosts": _list_url("dcim:device_list", tag=tag.slug),
            "vms": _list_url("virtualization:virtualmachine_list", tag=tag.slug),
            "vms_active": _list_url("virtualization:virtualmachine_list", tag=tag.slug, status="active"),
            "vms_offline": _list_url("virtualization:virtualmachine_list", tag=tag.slug, status="offline"),
        },
    }


def sync_health(settings):
    """Recent real (non-dry-run) jobs: history strip, success rate, next run."""
    from .models import VCenterSyncJob

    finished = list(
        VCenterSyncJob.objects.filter(dry_run=False)
        .exclude(status__in=(SyncJobStatusChoices.PENDING, SyncJobStatusChoices.RUNNING))
        .defer("log")[:_HISTORY_SIZE]
    )
    durations = [job.duration for job in finished if job.duration is not None]
    succeeded = [job for job in finished if job.status == SyncJobStatusChoices.SUCCESS]
    last_started = VCenterSyncJob.objects.filter(dry_run=False).order_by("-start_time").first()
    interval = INTERVALS.get(settings.sync_schedule)
    next_run = None
    if interval and last_started is not None:
        next_run = last_started.start_time + interval
        if next_run <= timezone.now():
            next_run = "soon"
    elif interval:
        next_run = "soon"
    return {
        "history": list(reversed(finished)),
        "success_rate": round(len(succeeded) * 100 / len(finished)) if finished else None,
        "avg_duration": sum(durations) / len(durations) if durations else None,
        "last_success": succeeded[0] if succeeded else None,
        "last_job": finished[0] if finished else None,
        "next_run": next_run,
    }


def last_changes(limit=15):
    """What the last real sync changed, taken from its log."""
    from .models import VCenterSyncJob

    job = (
        VCenterSyncJob.objects.filter(dry_run=False)
        .exclude(status__in=(SyncJobStatusChoices.PENDING, SyncJobStatusChoices.RUNNING))
        .first()
    )
    if job is None:
        return None, []
    changes = []
    for line in job.log.splitlines():
        match = _CHANGE_LINE.match(line)
        if not match:
            continue
        message = match.group("message")
        if " changed from " in message or message.startswith(("Creating new NetBox", "Deleting")):
            kind = "create" if message.startswith("Creating") else "delete" if message.startswith("Deleting") else "update"
            changes.append({"kind": kind, "message": message.split(" with data:")[0]})
    return job, changes[:limit] + ([{"kind": "more", "message": f"…還有 {len(changes) - limit} 筆"}] if len(changes) > limit else [])
