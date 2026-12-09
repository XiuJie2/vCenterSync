"""Web UI views for the vCenter Sync plugin."""

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from netbox.object_actions import AddObject, BulkDelete, BulkExport, DeleteObject, EditObject
from netbox.views import generic

from .filtersets import VCenterServerFilterSet, VCenterSyncJobFilterSet
from .choices import SyncScheduleChoices
from .forms import (
    VCenterServerFilterForm,
    VCenterServerForm,
    VCenterSyncJobFilterForm,
    VCenterSyncSettingsForm,
)
from .models import VCenterServer, VCenterSyncJob, VCenterSyncSettings
from .runner import alert_channels, engine_dependencies_missing
from .tables import VCenterServerTable, VCenterSyncJobTable
from .tasks import SyncAlreadyRunning, active_job, start_sync


def _setup_problems(settings):
    problems = []
    missing = engine_dependencies_missing()
    if missing:
        problems.append(f"NetBox 的 Python 環境缺少套件：{', '.join(missing)}（pip install pyvmomi aiodns）")
    if not settings.netbox_url or not settings.netbox_token:
        problems.append("還沒設定 NetBox API 位址或 token")
    if not VCenterServer.objects.filter(enabled=True).exists():
        problems.append("沒有啟用的 vCenter Server")
    return problems


class DashboardView(PermissionRequiredMixin, View):
    permission_required = "vcenter_sync_plugin.view_vcentersyncjob"

    def get(self, request):
        from .dashboard import inventory, last_changes, sync_health

        settings = VCenterSyncSettings.load()
        changes_job, changes = last_changes()
        return render(request, "vcenter_sync/dashboard.html", {
            "settings_obj": settings,
            "alert_channels": alert_channels(settings),
            "servers": VCenterServer.objects.select_related("site"),
            "jobs": VCenterSyncJob.objects.select_related("triggered_by").defer("log")[:8],
            "active_job": active_job(),
            "problems": _setup_problems(settings),
            "inv": inventory(settings),
            "health": sync_health(settings),
            "changes_job": changes_job,
            "changes": changes,
            "schedule_choices": SyncScheduleChoices.choices,
        })


class ScheduleView(PermissionRequiredMixin, View):
    """Change the sync schedule straight from the Dashboard."""

    permission_required = "vcenter_sync_plugin.change_vcentersyncsettings"

    def post(self, request):
        schedule = request.POST.get("sync_schedule")
        if schedule not in SyncScheduleChoices.values:
            messages.error(request, "無效的排程。")
        else:
            settings = VCenterSyncSettings.load()
            if settings.sync_schedule != schedule:
                settings.snapshot()
                settings.sync_schedule = schedule
                settings.save()
            messages.success(request, f"同步排程已設為 {SyncScheduleChoices(schedule).label}。")
        return redirect(reverse("plugins:vcenter_sync_plugin:dashboard"))


class TriggerSyncView(PermissionRequiredMixin, View):
    permission_required = "vcenter_sync_plugin.add_vcentersyncjob"

    def post(self, request):
        dry_run = request.POST.get("dry_run") == "1"
        try:
            job = start_sync("manual", user=request.user, dry_run=dry_run)
        except SyncAlreadyRunning as exc:
            messages.warning(request, str(exc))
            return redirect(exc.job.get_absolute_url())
        except Exception as exc:
            messages.error(request, f"無法開始同步：{exc}")
            return_url = request.POST.get("return_url")
            if not url_has_allowed_host_and_scheme(return_url, allowed_hosts={request.get_host()}):
                return_url = reverse("plugins:vcenter_sync_plugin:dashboard")
            return redirect(return_url)
        messages.success(request, f"{'試跑' if dry_run else '同步'}任務 #{job.pk} 已加入佇列。")
        return redirect(job.get_absolute_url())


class SettingsView(PermissionRequiredMixin, View):
    permission_required = "vcenter_sync_plugin.change_vcentersyncsettings"

    def _render(self, request, form):
        return render(request, "vcenter_sync/settings.html", {"form": form, "settings_obj": form.instance})

    def get(self, request):
        return self._render(request, VCenterSyncSettingsForm(instance=VCenterSyncSettings.load()))

    def post(self, request):
        form = VCenterSyncSettingsForm(request.POST, instance=VCenterSyncSettings.load())
        if form.is_valid():
            form.save()
            messages.success(request, "設定已儲存。")
            return redirect(reverse("plugins:vcenter_sync_plugin:settings"))
        return self._render(request, form)


# --- vCenter servers ---

class VCenterServerListView(generic.ObjectListView):
    queryset = VCenterServer.objects.select_related("site")
    table = VCenterServerTable
    filterset = VCenterServerFilterSet
    filterset_form = VCenterServerFilterForm
    actions = (AddObject, BulkExport, BulkDelete)


class VCenterServerView(generic.ObjectView):
    queryset = VCenterServer.objects.select_related("site")
    template_name = "vcenter_sync/vcenterserver.html"
    actions = (EditObject, DeleteObject)


class VCenterServerEditView(generic.ObjectEditView):
    queryset = VCenterServer.objects.all()
    form = VCenterServerForm


class VCenterServerDeleteView(generic.ObjectDeleteView):
    queryset = VCenterServer.objects.all()


class VCenterServerBulkDeleteView(generic.BulkDeleteView):
    queryset = VCenterServer.objects.all()
    filterset = VCenterServerFilterSet
    table = VCenterServerTable


# --- Sync jobs ---

class VCenterSyncJobListView(generic.ObjectListView):
    queryset = VCenterSyncJob.objects.select_related("triggered_by").defer("log")
    table = VCenterSyncJobTable
    filterset = VCenterSyncJobFilterSet
    filterset_form = VCenterSyncJobFilterForm
    actions = (BulkExport, BulkDelete)


class VCenterSyncJobView(generic.ObjectView):
    queryset = VCenterSyncJob.objects.select_related("triggered_by")
    template_name = "vcenter_sync/vcentersyncjob.html"
    actions = (DeleteObject,)

    def get_extra_context(self, request, instance):
        log_lines = []
        for line in instance.log.splitlines():
            level = ""
            if " - ERROR: " in line or line.startswith("Traceback"):
                level = "error"
            elif " - WARNING: " in line:
                level = "warning"
            elif line.startswith("[vcenter-sync]"):
                level = "note"
            log_lines.append((level, line))
        return {"log_lines": log_lines}


class VCenterSyncJobDeleteView(generic.ObjectDeleteView):
    queryset = VCenterSyncJob.objects.all()


class VCenterSyncJobBulkDeleteView(generic.BulkDeleteView):
    queryset = VCenterSyncJob.objects.all()
    filterset = VCenterSyncJobFilterSet
    table = VCenterSyncJobTable
