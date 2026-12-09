"""Database models for the vCenter Sync plugin."""

from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse

from netbox.models import NetBoxModel

from .choices import (
    LogLevelChoices,
    SyncJobStatusChoices,
    SyncJobTriggerChoices,
    SyncScheduleChoices,
)
from .fields import EncryptedTextField, SecretMaskMixin

DEFAULT_CACHE_DIRECTORY = "/var/lib/netbox-vcenter-sync/cache"


class VCenterSyncSettings(SecretMaskMixin, NetBoxModel):
    """Settings shared by every sync run (singleton, pk=1)."""

    secret_fields = ("netbox_token", "telegram_bot_token", "discord_bot_token")

    netbox_url = models.CharField(
        max_length=200,
        blank=True,
        help_text="NetBox API 位址，例如 https://netbox（同步程式透過 API 寫入 NetBox）",
    )
    netbox_token = EncryptedTextField(blank=True, help_text="NetBox API token（需要寫入權限）")
    netbox_validate_tls = models.BooleanField(default=False, help_text="驗證 NetBox 的 TLS 憑證")

    primary_tag = models.CharField(
        max_length=50,
        default="vCenter",
        help_text="同步的物件都會加上此標籤；不再出現在 vCenter 的物件會加上「<標籤>: Orphaned」",
    )
    cpu_cores_as_int = models.BooleanField(
        default=True,
        help_text="自訂欄位 host_cpu_cores 只寫入核心數（整數）；關閉則寫成「核心數 CPU 型號」文字",
    )
    prune_enabled = models.BooleanField(
        default=False,
        help_text="自動刪除已標記 Orphaned 超過指定天數的物件",
    )
    prune_delay_in_days = models.PositiveIntegerField(default=30)

    sync_schedule = models.CharField(
        max_length=20,
        choices=SyncScheduleChoices,
        default=SyncScheduleChoices.DISABLED,
        help_text="排程由 cron 每 15 分鐘執行 manage.py run_vcenter_scheduled_syncs 檢查",
    )
    log_level = models.CharField(max_length=10, choices=LogLevelChoices, default=LogLevelChoices.INFO)
    cache_directory = models.CharField(
        max_length=300,
        default=DEFAULT_CACHE_DIRECTORY,
        blank=True,
        help_text="NetBox 物件快取目錄，可加快同步（留空 = 不使用快取）",
    )
    job_retention_days = models.PositiveIntegerField(
        default=90,
        help_text="同步紀錄保留天數（0 = 不自動刪除）",
    )

    telegram_bot_token = EncryptedTextField(blank=True)
    telegram_chat_id = models.CharField(max_length=100, blank=True)
    discord_bot_token = EncryptedTextField(blank=True)
    discord_channel_id = models.CharField(
        max_length=30,
        blank=True,
        validators=[RegexValidator(r"^\d+$", "Discord channel ID 只能是數字")],
        help_text="Discord 開啟開發者模式後，在頻道上按右鍵 → 複製頻道 ID",
    )
    alert_on_errors = models.BooleanField(
        default=True,
        help_text="同步失敗或有錯誤時發通知（Telegram、Discord，有設定的都會發）",
    )

    class Meta:
        verbose_name = "vCenter Sync Settings"
        verbose_name_plural = "vCenter Sync Settings"

    def __str__(self):
        return "vCenter Sync Settings"

    def get_absolute_url(self):
        return reverse("plugins:vcenter_sync_plugin:settings")

    def save(self, *args, **kwargs):
        self.pk = 1
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """The settings row is never deleted."""

    @classmethod
    def load(cls):
        settings, _ = cls.objects.get_or_create(pk=1)
        return settings


class VCenterServer(SecretMaskMixin, NetBoxModel):
    """One vCenter, synced as a netbox-sync source."""

    secret_fields = ("password",)

    name = models.CharField(
        max_length=64,
        unique=True,
        validators=[RegexValidator(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", "只能用英數字、點、底線、減號")],
        help_text="來源名稱（英數字），會出現在同步記錄中",
    )
    description = models.CharField(max_length=200, blank=True)
    host = models.CharField(max_length=200, help_text="vCenter 主機名稱或 IP")
    port = models.PositiveIntegerField(default=443)
    username = models.CharField(max_length=100)
    password = EncryptedTextField()
    validate_tls = models.BooleanField(default=False, help_text="驗證 vCenter 的 TLS 憑證")
    enabled = models.BooleanField(default=True)

    site = models.ForeignKey(
        "dcim.Site",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="叢集、主機、VM 的預設 site（留空 = 自動建立「vCenter: <名稱>」）",
    )
    host_role = models.CharField(
        max_length=100,
        default="ESXI",
        blank=True,
        help_text="ESXi 主機的 Device Role（留空 = Server）",
    )
    host_name_template = models.CharField(
        max_length=100,
        default="esxi{last_octet}",
        blank=True,
        help_text="以 IP 加入 vCenter 的主機改用這個名稱，可用 {last_octet}、{ip}（留空 = 保留 IP）",
    )
    permitted_subnets = models.CharField(
        max_length=500,
        default="10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16",
        help_text="只同步這些網段的 IP（逗號分隔，可用 !網段 排除）",
    )
    extra_options = models.TextField(
        blank=True,
        help_text=(
            "其他 netbox-sync 來源選項，每行一個「選項 = 值」，例如 "
            "cluster_exclude_filter = Test.*。選項說明見 netbox-sync 文件。"
        ),
    )

    last_sync = models.DateTimeField(null=True, blank=True)
    last_sync_status = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "vCenter Server"
        verbose_name_plural = "vCenter Servers"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("plugins:vcenter_sync_plugin:vcenterserver", args=[self.pk])

    def parsed_extra_options(self):
        """{option: value} from extra_options; lines starting with # or ; are skipped."""
        options = {}
        for raw in (self.extra_options or "").splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", ";")) or "=" not in line:
                continue
            key, value = line.split("=", 1)
            options[key.strip().lower()] = value.strip()
        return options


class VCenterSyncJob(NetBoxModel):
    """One run of netbox-sync over all enabled vCenter servers."""

    status = models.CharField(
        max_length=20,
        choices=SyncJobStatusChoices,
        default=SyncJobStatusChoices.PENDING,
    )
    trigger = models.CharField(
        max_length=20,
        choices=SyncJobTriggerChoices,
        default=SyncJobTriggerChoices.MANUAL,
    )
    triggered_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    dry_run = models.BooleanField(default=False, help_text="試跑：只讀取與比對，不寫入 NetBox")
    start_time = models.DateTimeField(auto_now_add=True)
    end_time = models.DateTimeField(null=True, blank=True)
    servers = models.JSONField(default=list, blank=True)
    exit_code = models.IntegerField(null=True, blank=True)
    error = models.TextField(blank=True)
    summary = models.JSONField(default=dict, blank=True)
    log = models.TextField(blank=True)

    class Meta:
        ordering = ["-start_time"]
        indexes = [models.Index(fields=["status", "start_time"])]
        verbose_name = "vCenter Sync Job"
        verbose_name_plural = "vCenter Sync Jobs"

    def __str__(self):
        return f"#{self.pk} {self.get_status_display()}"

    def get_absolute_url(self):
        return reverse("plugins:vcenter_sync_plugin:vcentersyncjob", args=[self.pk])

    @property
    def is_active(self):
        return self.status in (SyncJobStatusChoices.PENDING, SyncJobStatusChoices.RUNNING)

    @property
    def duration(self):
        if self.end_time and self.start_time:
            return (self.end_time - self.start_time).total_seconds()
        return None

    def get_status_color(self):
        return {
            SyncJobStatusChoices.PENDING: "secondary",
            SyncJobStatusChoices.RUNNING: "primary",
            SyncJobStatusChoices.SUCCESS: "success",
            SyncJobStatusChoices.PARTIAL: "warning",
            SyncJobStatusChoices.FAILED: "danger",
        }.get(self.status, "secondary")
