"""Start a vCenter sync when the schedule in Settings is due; delete old jobs.

Run from cron every 15 minutes:
    */15 * * * * cd /opt/netbox/netbox && /opt/netbox/venv/bin/python manage.py run_vcenter_scheduled_syncs
"""

import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

INTERVALS = {
    "hourly": datetime.timedelta(hours=1),
    "every_3h": datetime.timedelta(hours=3),
    "every_6h": datetime.timedelta(hours=6),
    "daily": datetime.timedelta(days=1),
    "weekly": datetime.timedelta(weeks=1),
}
# Cron runs every 15 minutes; a little slack keeps "hourly" from slipping to 75 minutes.
_SLACK = datetime.timedelta(minutes=5)


def is_due(schedule, last_start, now):
    interval = INTERVALS.get(schedule)
    if interval is None:
        return False
    return last_start is None or now - last_start >= interval - _SLACK


class Command(BaseCommand):
    help = "Start a scheduled vCenter sync when due and delete jobs past the retention period."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only print what would happen.")

    def handle(self, *args, **options):
        from vcenter_sync_plugin.models import VCenterSyncJob, VCenterSyncSettings
        from vcenter_sync_plugin.tasks import SyncAlreadyRunning, start_sync

        settings = VCenterSyncSettings.load()
        now = timezone.now()

        if settings.job_retention_days and not options["dry_run"]:
            cutoff = now - datetime.timedelta(days=settings.job_retention_days)
            deleted, _ = VCenterSyncJob.objects.filter(start_time__lt=cutoff).delete()
            if deleted:
                self.stdout.write(f"Deleted {deleted} old vCenter sync job(s).")

        last = VCenterSyncJob.objects.filter(dry_run=False).order_by("-start_time").first()
        if not is_due(settings.sync_schedule, last.start_time if last else None, now):
            self.stdout.write("vCenter sync not due.")
            return
        if options["dry_run"]:
            self.stdout.write("[dry-run] Would start a scheduled vCenter sync.")
            return
        try:
            job = start_sync("scheduled")
        except SyncAlreadyRunning as exc:
            self.stdout.write(f"Skipped: {exc}")
            return
        self.stdout.write(self.style.SUCCESS(f"Started scheduled vCenter sync job #{job.pk}."))
