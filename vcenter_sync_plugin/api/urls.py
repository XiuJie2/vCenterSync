"""REST API routes, mounted by NetBox under /api/plugins/vcenter-sync/."""

from netbox.api.routers import NetBoxRouter

from . import views

app_name = "vcenter_sync_plugin-api"

router = NetBoxRouter()
router.APIRootView.cls_name = "VCenterSyncRootView"
router.register("servers", views.VCenterServerViewSet)
router.register("jobs", views.VCenterSyncJobViewSet)

urlpatterns = router.urls
