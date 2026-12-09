"""Run the bundled netbox-sync engine for a VCenterSyncJob.

The engine runs as a separate Python process: it keeps module-level state and
calls exit(), so it must not run inside the RQ worker itself. All settings go
to it as NBS_* environment variables, so no credentials are written to disk.
"""

import datetime
import html
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from django.utils import timezone

from .choices import SyncJobStatusChoices

logger = logging.getLogger(__name__)

ENGINE_DIR = Path(__file__).resolve().parent / "engine"
ENGINE_SCRIPT = ENGINE_DIR / "netbox-sync.py"

# The engine is killed after this long.
MAX_RUNTIME = datetime.timedelta(minutes=50)
# Pending/running jobs older than this are treated as dead.
STALE_AFTER = datetime.timedelta(hours=2)
# How often the streamed log is written to the job while the engine runs.
_FLUSH_SECONDS = 3
_MAX_LOG_CHARS = 2_000_000
_OPTION_NAME = re.compile(r"^[a-z0-9_]+$")
_LOG_LINE = re.compile(r"^\S+ \S+ - (?P<level>[A-Z]+\d?): (?P<message>.*)$")


class ConfigurationError(Exception):
    """The plugin settings are not complete enough to run a sync."""


def engine_dependencies_missing():
    """Names of the engine's Python packages that are not installed."""
    import importlib.util

    return [name for name in ("pyVmomi", "aiodns", "packaging", "yaml") if importlib.util.find_spec(name) is None]


def _netbox_env(settings):
    if not settings.netbox_url or not settings.netbox_token:
        raise ConfigurationError("請先在 Settings 填寫 NetBox API 位址和 token")
    url = urlparse(settings.netbox_url if "://" in settings.netbox_url else f"https://{settings.netbox_url}")
    if not url.hostname:
        raise ConfigurationError(f"NetBox API 位址無法解析：{settings.netbox_url}")
    env = {
        "NBS_NETBOX_API_TOKEN": settings.netbox_token,
        "NBS_NETBOX_HOST_FQDN": url.hostname,
        "NBS_NETBOX_DISABLE_TLS": "true" if url.scheme == "http" else "false",
        "NBS_NETBOX_VALIDATE_TLS_CERTS": "true" if settings.netbox_validate_tls else "false",
        "NBS_NETBOX_PRUNE_ENABLED": "true" if settings.prune_enabled else "false",
        "NBS_NETBOX_PRUNE_DELAY_IN_DAYS": str(settings.prune_delay_in_days),
    }
    if url.port:
        env["NBS_NETBOX_PORT"] = str(url.port)
    if settings.cache_directory:
        env["NBS_NETBOX_USE_CACHING"] = "true"
        env["NBS_NETBOX_CACHE_DIRECTORY_LOCATION"] = settings.cache_directory
    else:
        env["NBS_NETBOX_USE_CACHING"] = "false"
    return env


def _source_env(index, server):
    prefix = f"NBS_SOURCE_{index}_"
    options = {
        "type": "vmware",
        "enabled": "true",
        "host_fqdn": server.host,
        "port": str(server.port),
        "username": server.username,
        "password": server.password,
        "validate_tls_certs": "true" if server.validate_tls else "false",
        "permitted_subnets": server.permitted_subnets,
    }
    if server.host_role:
        options["host_role_relation"] = f".* = {server.host_role}"
    for key, value in server.parsed_extra_options().items():
        if not _OPTION_NAME.match(key):
            raise ConfigurationError(f"{server.name} 的其他選項名稱不正確：{key}")
        if key in ("name", "type", "enabled"):
            continue
        options[key] = value
    env = {f"{prefix}NAME": server.name}
    env.update({f"{prefix}{key.upper()}": value for key, value in options.items()})
    return env


def build_environment(settings, servers, base_env=None):
    """Return (env, secrets) for running the engine over ``servers``."""
    if not servers:
        raise ConfigurationError("沒有啟用的 vCenter，請先新增或啟用 vCenter Server")
    base_env = os.environ if base_env is None else base_env
    env = {key: value for key, value in base_env.items() if not key.startswith("NBS_")}
    env.pop("PYTHONPATH", None)
    env.pop("DJANGO_SETTINGS_MODULE", None)
    env.update({
        "PYTHONPATH": str(ENGINE_DIR),
        "PYTHONNOUSERSITE": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    env.update(_netbox_env(settings))
    for index, server in enumerate(servers, start=1):
        env.update(_source_env(index, server))
    env.update({
        "NBS_PLUGIN_PRIMARY_TAG": settings.primary_tag or "NetBox-synced",
        "NBS_PLUGIN_NO_SOURCE_TAG": "1",
        "NBS_PLUGIN_CPU_CORES_AS_INT": "1" if settings.cpu_cores_as_int else "0",
        "NBS_PLUGIN_DEFAULT_SITES": json.dumps({s.name: s.site.name for s in servers if s.site}),
        "NBS_PLUGIN_HOST_NAME_TEMPLATES": json.dumps(
            {s.name: s.host_name_template for s in servers if s.host_name_template}
        ),
    })
    secrets = [settings.netbox_token, *(s.password for s in servers)]
    return env, [s for s in secrets if s]


def redact(text, secrets):
    for secret in secrets:
        text = text.replace(secret, "********")
    return text


def summarize(log_text):
    """Counts and the first error messages from an engine log."""
    summary = {"errors": 0, "warnings": 0, "created": 0, "updated": 0, "deleted": 0, "error_messages": []}
    for line in log_text.splitlines():
        match = _LOG_LINE.match(line)
        if not match:
            continue
        level, message = match.group("level"), match.group("message")
        if level == "ERROR":
            summary["errors"] += 1
            if len(summary["error_messages"]) < 10:
                summary["error_messages"].append(message[:300])
        elif level == "WARNING":
            summary["warnings"] += 1
        elif level == "INFO":
            if message.startswith("Creating new NetBox"):
                summary["created"] += 1
            elif message.startswith("Updating NetBox"):
                summary["updated"] += 1
            elif message.startswith("Deleting"):
                summary["deleted"] += 1
    return summary


def _trim(log_text):
    if len(log_text) <= _MAX_LOG_CHARS:
        return log_text
    half = _MAX_LOG_CHARS // 2
    return log_text[:half] + "\n... (log truncated) ...\n" + log_text[-half:]


def _prepare_cache_directory(settings, env, lines):
    if not settings.cache_directory:
        return
    try:
        Path(settings.cache_directory).mkdir(parents=True, exist_ok=True)
        if not os.access(settings.cache_directory, os.W_OK):
            raise PermissionError(settings.cache_directory)
    except OSError as exc:
        lines.append(f"[vcenter-sync] 快取目錄無法使用（{exc}），本次不使用快取")
        env["NBS_NETBOX_USE_CACHING"] = "false"
        env.pop("NBS_NETBOX_CACHE_DIRECTORY_LOCATION", None)


def run_engine(job, settings, servers):
    """Run the engine, streaming its log into ``job``. Returns (exit_code, log_text)."""
    from .models import VCenterSyncJob

    env, secrets = build_environment(settings, servers)
    lines = []
    _prepare_cache_directory(settings, env, lines)
    command = [sys.executable, "-u", str(ENGINE_SCRIPT), "-l", settings.log_level or "INFO"]
    if job.dry_run:
        command.append("-n")

    process = subprocess.Popen(
        command,
        cwd=str(ENGINE_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    timed_out = threading.Event()

    def _kill():
        timed_out.set()
        process.kill()

    timer = threading.Timer(MAX_RUNTIME.total_seconds(), _kill)
    timer.start()
    last_flush = 0.0
    try:
        for line in process.stdout:
            lines.append(redact(line.rstrip("\n"), secrets))
            if time.monotonic() - last_flush >= _FLUSH_SECONDS:
                text = _trim("\n".join(lines))
                VCenterSyncJob.objects.filter(pk=job.pk).update(log=text, summary=summarize(text))
                last_flush = time.monotonic()
        exit_code = process.wait()
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
    if timed_out.is_set():
        lines.append(f"[vcenter-sync] 執行超過 {int(MAX_RUNTIME.total_seconds() // 60)} 分鐘，已強制停止")
    return exit_code, _trim("\n".join(lines))


def expire_stale_jobs():
    """Mark pending/running jobs whose worker evidently died as failed."""
    from .choices import ACTIVE_JOB_STATUSES
    from .models import VCenterSyncJob

    return VCenterSyncJob.objects.filter(
        status__in=ACTIVE_JOB_STATUSES, start_time__lt=timezone.now() - STALE_AFTER
    ).update(status=SyncJobStatusChoices.FAILED, end_time=timezone.now(), error="Worker 沒有回應，任務已逾時")


def run_job(job_id):
    """Entry point for the RQ worker."""
    from .models import VCenterServer, VCenterSyncJob, VCenterSyncSettings

    job = VCenterSyncJob.objects.get(pk=job_id)
    if job.status != SyncJobStatusChoices.PENDING:
        return {"status": job.status, "job_id": job.pk}
    settings = VCenterSyncSettings.load()
    servers = list(VCenterServer.objects.filter(enabled=True).select_related("site"))
    VCenterSyncJob.objects.filter(pk=job.pk).update(
        status=SyncJobStatusChoices.RUNNING, servers=[s.name for s in servers]
    )

    error = ""
    exit_code = None
    log_text = ""
    try:
        exit_code, log_text = run_engine(job, settings, servers)
    except ConfigurationError as exc:
        error = str(exc)
    except Exception as exc:
        logger.exception("vCenter sync job %s failed", job.pk)
        error = f"{type(exc).__name__}: {exc}"

    summary = summarize(log_text)
    if error:
        status = SyncJobStatusChoices.FAILED
    elif exit_code != 0:
        status = SyncJobStatusChoices.FAILED
        error = summary["error_messages"][-1] if summary["error_messages"] else f"同步程式結束代碼 {exit_code}"
    elif summary["errors"]:
        status = SyncJobStatusChoices.PARTIAL
    else:
        status = SyncJobStatusChoices.SUCCESS

    now = timezone.now()
    VCenterSyncJob.objects.filter(pk=job.pk).update(
        status=status, end_time=now, exit_code=exit_code, error=error, summary=summary, log=log_text
    )
    if not job.dry_run:
        VCenterServer.objects.filter(pk__in=[s.pk for s in servers]).update(
            last_sync=now, last_sync_status=status
        )
        job.refresh_from_db()
        if status != SyncJobStatusChoices.SUCCESS and settings.alert_on_errors:
            send_failure_alert(settings, job)
    return {"status": status, "job_id": job.pk}


_DISCORD_COLOR_FAILED = 0xED4245  # red
_DISCORD_COLOR_ERRORS = 0xF5A623  # orange
_DISCORD_MARKDOWN = re.compile(r"([\\*_~`|>])")


def alert_channels(settings):
    """Names of the alert channels that are fully configured."""
    channels = []
    if settings.telegram_bot_token and settings.telegram_chat_id:
        channels.append("Telegram")
    if settings.discord_bot_token and settings.discord_channel_id:
        channels.append("Discord")
    return channels


def _alert_content(job):
    """(failed, title, lines) for a failed sync or one with errors. Lines are plain text."""
    failed = job.status == SyncJobStatusChoices.FAILED
    summary = job.summary or {}
    title = f"{'🔴' if failed else '🟠'} vCenter 同步{'失敗' if failed else '有錯誤'}"
    lines = [
        f"📋 任務: #{job.pk}（{job.get_trigger_display()}）",
        f"🖥️ vCenter: {', '.join(job.servers or []) or '—'}",
        f"📅 時間: {timezone.localtime(job.end_time or timezone.now()).strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    if job.error:
        lines.append(f"❌ {job.error[:300]}")
    if summary.get("errors"):
        lines.append(f"❌ 錯誤 {summary['errors']} 筆：")
        lines.extend(f"• {m[:200]}" for m in summary.get("error_messages", [])[:5])
    return failed, title, lines


def _send_telegram(settings, title, lines):
    import requests

    text = "\n".join([f"<b>{html.escape(title)}</b>", ""] + [html.escape(line) for line in lines])
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            data={"chat_id": settings.telegram_chat_id, "text": text, "parse_mode": "HTML"},
            timeout=10,
        )
        if response.status_code == 200:
            return True
        logger.warning("Telegram alert failed: HTTP %s", response.status_code)
    except Exception as exc:
        # The request URL contains the bot token, so don't log the exception text.
        logger.warning("Telegram alert failed: %s", type(exc).__name__)
    return False


def _send_discord(settings, failed, title, lines):
    import requests

    description = "\n".join(_DISCORD_MARKDOWN.sub(r"\\\1", line) for line in lines)
    if len(description) > 4096:
        description = description[:4086] + "\n…(截斷)"
    embed = {
        "title": title[:256],
        "description": description,
        "color": _DISCORD_COLOR_FAILED if failed else _DISCORD_COLOR_ERRORS,
    }
    try:
        response = requests.post(
            f"https://discord.com/api/v10/channels/{settings.discord_channel_id}/messages",
            json={"embeds": [embed]},
            headers={"Authorization": f"Bot {settings.discord_bot_token}"},
            timeout=10,
        )
        if response.status_code == 200:
            return True
        logger.warning("Discord alert failed: HTTP %s %s", response.status_code, response.text[:200])
    except Exception as exc:
        logger.warning("Discord alert failed: %s", exc)
    return False


def send_failure_alert(settings, job):
    """Alert for a failed sync or one with errors, sent to every configured channel.

    Returns None when no channel is configured, otherwise True when every channel succeeded.
    """
    channels = alert_channels(settings)
    if not channels:
        return None
    failed, title, lines = _alert_content(job)
    results = []
    if "Telegram" in channels:
        results.append(_send_telegram(settings, title, lines))
    if "Discord" in channels:
        results.append(_send_discord(settings, failed, title, lines))
    return all(results)
