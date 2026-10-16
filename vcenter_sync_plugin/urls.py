"""UI routes, mounted by NetBox under /plugins/vcenter-sync/."""

from django.urls import path

from netbox.views.generic import ObjectChangeLogView

from . import views
from .models import VCenterServer, VCenterSyncJob

app_name = "vcenter_sync_plugin"

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("sync/", views.TriggerSyncView.as_view(), name="trigger-sync"),
    path("settings/", views.SettingsView.as_view(), name="settings"),
    path("schedule/", views.ScheduleView.as_view(), name="schedule"),

    path("servers/", views.VCenterServerListView.as_view(), name="vcenterserver_list"),
    path("servers/add/", views.VCenterServerEditView.as_view(), name="vcenterserver_add"),
    path("servers/delete/", views.VCenterServerBulkDeleteView.as_view(), name="vcenterserver_bulk_delete"),
    path("servers/<int:pk>/", views.VCenterServerView.as_view(), name="vcenterserver"),
    path("servers/<int:pk>/edit/", views.VCenterServerEditView.as_view(), name="vcenterserver_edit"),
    path("servers/<int:pk>/delete/", views.VCenterServerDeleteView.as_view(), name="vcenterserver_delete"),
    path(
        "servers/<int:pk>/changelog/",
        ObjectChangeLogView.as_view(),
        name="vcenterserver_changelog",
        kwargs={"model": VCenterServer},
    ),

    path("jobs/", views.VCenterSyncJobListView.as_view(), name="vcentersyncjob_list"),
    path("jobs/delete/", views.VCenterSyncJobBulkDeleteView.as_view(), name="vcentersyncjob_bulk_delete"),
    path("jobs/<int:pk>/", views.VCenterSyncJobView.as_view(), name="vcentersyncjob"),
    path("jobs/<int:pk>/delete/", views.VCenterSyncJobDeleteView.as_view(), name="vcentersyncjob_delete"),
    path(
        "jobs/<int:pk>/changelog/",
        ObjectChangeLogView.as_view(),
        name="vcentersyncjob_changelog",
        kwargs={"model": VCenterSyncJob},
    ),
]
