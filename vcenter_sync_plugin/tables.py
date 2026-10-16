import django_tables2 as tables

from netbox.tables import NetBoxTable, columns

from .models import VCenterServer, VCenterSyncJob


class VCenterServerTable(NetBoxTable):
    name = tables.Column(linkify=True)
    host = tables.Column()
    enabled = columns.BooleanColumn()
    site = tables.Column(linkify=True)
    last_sync = columns.DateTimeColumn()
    last_sync_status = tables.TemplateColumn(
        template_code=(
            "{% if value == 'success' %}<span class=\"badge text-bg-success\">Success</span>"
            "{% elif value == 'partial' %}<span class=\"badge text-bg-warning\">有錯誤</span>"
            "{% elif value == 'failed' %}<span class=\"badge text-bg-danger\">Failed</span>"
            "{% else %}—{% endif %}"
        ),
        verbose_name="Last Status",
    )
    tags = columns.TagColumn(url_name="plugins:vcenter_sync_plugin:vcenterserver_list")
    actions = columns.ActionsColumn(actions=("edit", "delete", "changelog"))

    class Meta(NetBoxTable.Meta):
        model = VCenterServer
        fields = ("pk", "name", "description", "host", "port", "username", "enabled", "site",
                  "host_role", "last_sync", "last_sync_status", "tags")
        default_columns = ("name", "host", "enabled", "site", "last_sync", "last_sync_status")


class VCenterSyncJobTable(NetBoxTable):
    id = tables.Column(linkify=True, verbose_name="ID")
    status = columns.ChoiceFieldColumn()
    trigger = columns.ChoiceFieldColumn()
    dry_run = columns.BooleanColumn(verbose_name="試跑")
    start_time = columns.DateTimeColumn()
    end_time = columns.DateTimeColumn()
    duration = tables.TemplateColumn(
        template_code="{% if record.duration is not None %}{{ record.duration|floatformat:0 }} 秒{% else %}—{% endif %}",
        orderable=False,
        verbose_name="耗時",
    )
    changes = tables.TemplateColumn(
        template_code=(
            "{% with s=record.summary %}"
            "{% if s.created %}<span class=\"badge text-bg-success\">+{{ s.created }}</span> {% endif %}"
            "{% if s.updated %}<span class=\"badge text-bg-info\">~{{ s.updated }}</span> {% endif %}"
            "{% if s.deleted %}<span class=\"badge text-bg-secondary\">-{{ s.deleted }}</span> {% endif %}"
            "{% if s.errors %}<span class=\"badge text-bg-danger\">{{ s.errors }} 錯誤</span> {% endif %}"
            "{% if s.warnings %}<span class=\"badge text-bg-warning\">{{ s.warnings }} 警告</span>{% endif %}"
            "{% endwith %}"
        ),
        orderable=False,
        verbose_name="變更",
    )
    triggered_by = tables.Column()
    actions = columns.ActionsColumn(actions=("delete",))

    class Meta(NetBoxTable.Meta):
        model = VCenterSyncJob
        fields = ("pk", "id", "status", "trigger", "dry_run", "start_time", "end_time", "duration",
                  "changes", "triggered_by", "error")
        default_columns = ("id", "status", "trigger", "dry_run", "start_time", "duration", "changes",
                           "triggered_by")
