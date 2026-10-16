"""Menu entries for the vCenter Sync plugin."""

from netbox.choices import ButtonColorChoices
from netbox.plugins import PluginMenu, PluginMenuButton, PluginMenuItem

menu = PluginMenu(
    label="vCenter Sync",
    icon_class="mdi mdi-cloud-sync",
    groups=(
        ("vCenter Sync", (
            PluginMenuItem(
                link="plugins:vcenter_sync_plugin:dashboard",
                link_text="Dashboard",
                permissions=["vcenter_sync_plugin.view_vcentersyncjob"],
            ),
            PluginMenuItem(
                link="plugins:vcenter_sync_plugin:vcenterserver_list",
                link_text="vCenter Servers",
                permissions=["vcenter_sync_plugin.view_vcenterserver"],
                buttons=(
                    PluginMenuButton(
                        "plugins:vcenter_sync_plugin:vcenterserver_add",
                        "Add vCenter",
                        "mdi mdi-plus-thick",
                        ButtonColorChoices.GREEN,
                        permissions=["vcenter_sync_plugin.add_vcenterserver"],
                    ),
                ),
            ),
            PluginMenuItem(
                link="plugins:vcenter_sync_plugin:vcentersyncjob_list",
                link_text="Sync Jobs",
                permissions=["vcenter_sync_plugin.view_vcentersyncjob"],
            ),
            PluginMenuItem(
                link="plugins:vcenter_sync_plugin:settings",
                link_text="Settings",
                permissions=["vcenter_sync_plugin.change_vcentersyncsettings"],
            ),
        )),
    ),
)
