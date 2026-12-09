"""Forms for the vCenter Sync plugin UI."""

from django import forms

from dcim.models import Site
from netbox.forms import NetBoxModelFilterSetForm, NetBoxModelForm
from utilities.forms.fields import DynamicModelChoiceField
from utilities.forms.rendering import FieldSet

from .choices import SyncJobStatusChoices, SyncJobTriggerChoices
from .models import VCenterServer, VCenterSyncJob, VCenterSyncSettings


class _SecretWidget(forms.PasswordInput):
    """Never sends a stored secret back to the browser."""

    def __init__(self):
        super().__init__(render_value=False)


class _KeepSecretsMixin:
    """Secret fields are rendered empty; leaving one blank keeps the stored value.

    secret_form_fields lists the form fields that hold secrets.
    """

    secret_form_fields = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.secret_form_fields:
            if self._has_stored(name):
                field = self.fields[name]
                field.required = False
                field.widget.attrs["placeholder"] = "已設定，留空則不變更"

    def _has_stored(self, name):
        return bool(self.instance.pk and getattr(self.instance, name, ""))

    def clean(self):
        super().clean()
        # NetBoxModelForm.clean() returns None, so use self.cleaned_data.
        cleaned_data = self.cleaned_data
        for name in self.secret_form_fields:
            if not cleaned_data.get(name) and self._has_stored(name):
                cleaned_data[name] = getattr(self.instance, name)
        return cleaned_data


class VCenterServerForm(_KeepSecretsMixin, NetBoxModelForm):
    secret_form_fields = ("password",)
    password = forms.CharField(widget=_SecretWidget())
    site = DynamicModelChoiceField(
        queryset=Site.objects.all(),
        required=False,
        help_text="叢集、主機、VM 的預設 site（留空 = 自動建立「vCenter: <名稱>」）",
    )

    fieldsets = (
        FieldSet("name", "description", "enabled", name="vCenter"),
        FieldSet("host", "port", "username", "password", "validate_tls", name="連線"),
        FieldSet("site", "host_role", "host_name_template", "permitted_subnets", name="NetBox 對應"),
        FieldSet("extra_options", "tags", name="進階"),
    )

    class Meta:
        model = VCenterServer
        fields = (
            "name",
            "description",
            "enabled",
            "host",
            "port",
            "username",
            "password",
            "validate_tls",
            "site",
            "host_role",
            "host_name_template",
            "permitted_subnets",
            "extra_options",
            "tags",
        )
        widgets = {"extra_options": forms.Textarea(attrs={"rows": 4, "class": "font-monospace"})}

    def clean_extra_options(self):
        value = self.cleaned_data.get("extra_options", "")
        for number, raw in enumerate(value.splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith(("#", ";")):
                continue
            if "=" not in line:
                raise forms.ValidationError(f"第 {number} 行缺少「=」：{line}")
        return value


class VCenterSyncSettingsForm(_KeepSecretsMixin, forms.ModelForm):
    secret_form_fields = ("netbox_token", "telegram_bot_token", "discord_bot_token")
    netbox_token = forms.CharField(widget=_SecretWidget(), required=False, label="NetBox API token")
    telegram_bot_token = forms.CharField(widget=_SecretWidget(), required=False, label="Telegram bot token")
    discord_bot_token = forms.CharField(
        widget=_SecretWidget(),
        required=False,
        label="Discord bot token",
        help_text="Bot 需加入伺服器，並在該頻道有「檢視頻道」「傳送訊息」「嵌入連結」權限",
    )

    class Meta:
        model = VCenterSyncSettings
        fields = (
            "netbox_url",
            "netbox_token",
            "netbox_validate_tls",
            "sync_schedule",
            "log_level",
            "primary_tag",
            "cpu_cores_as_int",
            "prune_enabled",
            "prune_delay_in_days",
            "cache_directory",
            "job_retention_days",
            "alert_on_errors",
            "telegram_bot_token",
            "telegram_chat_id",
            "discord_bot_token",
            "discord_channel_id",
        )
        labels = {
            "netbox_url": "NetBox API 位址",
            "netbox_validate_tls": "驗證 TLS 憑證",
            "sync_schedule": "同步排程",
            "log_level": "Log 等級",
            "primary_tag": "同步標籤",
            "cpu_cores_as_int": "CPU 核心數存成整數",
            "prune_enabled": "自動刪除 Orphaned 物件",
            "prune_delay_in_days": "Orphaned 幾天後刪除",
            "cache_directory": "快取目錄",
            "job_retention_days": "同步紀錄保留天數",
            "alert_on_errors": "錯誤時通知",
            "telegram_chat_id": "Telegram chat ID",
            "discord_channel_id": "Discord channel ID",
        }


class VCenterServerFilterForm(NetBoxModelFilterSetForm):
    model = VCenterServer
    enabled = forms.NullBooleanField(required=False)


class VCenterSyncJobFilterForm(NetBoxModelFilterSetForm):
    model = VCenterSyncJob
    status = forms.MultipleChoiceField(choices=SyncJobStatusChoices.choices, required=False)
    trigger = forms.MultipleChoiceField(choices=SyncJobTriggerChoices.choices, required=False)
    dry_run = forms.NullBooleanField(required=False)
