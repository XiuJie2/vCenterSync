"""NetBox plugin entrypoint for vCenter Sync."""

from netbox.plugins import PluginConfig

__version__ = "0.1.0"


class VCenterSyncPluginConfig(PluginConfig):

    name = "vcenter_sync_plugin"
    verbose_name = "vCenter Sync"
    description = "Synchronize VMware vCenter inventory into NetBox (runs the bundled netbox-sync engine)."
    author = "lixiujie85"
    author_email = "lixiujie85@gmail.com"
    version = __version__
    base_url = "vcenter-sync"
    min_version = "4.5.0"
    max_version = "4.6.99"

    queues = ["default"]
    required_settings = []
    default_settings = {}


config = VCenterSyncPluginConfig
