"""Creating and queueing sync jobs on NetBox's RQ worker."""

from django.utils import timezone

from .choices import ACTIVE_JOB_STATUSES, SyncJobStatusChoices
from .models import VCenterSyncJob

# RQ's own timeout; longer than runner.MAX_RUNTIME so the runner can record the result.
_RQ_JOB_TIMEOUT = 60 * 60


class SyncAlreadyRunning(Exception):
    def __init__(self, job):
        super().__init__(f"同步任務 #{job.pk} 還在執行中")
        self.job = job


def active_job():
    from .runner import expire_stale_jobs

    expire_stale_jobs()
    return VCenterSyncJob.objects.filter(status__in=ACTIVE_JOB_STATUSES).order_by("start_time").first()


def start_sync(trigger, user=None, dry_run=False):
    """Create a job and queue it. Raises SyncAlreadyRunning when one is active."""
    import django_rq

    from .runner import run_job

    running = active_job()
    if running is not None:
        raise SyncAlreadyRunning(running)
    job = VCenterSyncJob.objects.create(
        trigger=trigger,
        triggered_by=user if user is not None and user.is_authenticated else None,
        dry_run=dry_run,
    )
    try:
        django_rq.get_queue("default").enqueue(run_job, job.pk, job_timeout=_RQ_JOB_TIMEOUT)
    except Exception as exc:
        VCenterSyncJob.objects.filter(pk=job.pk).update(
            status=SyncJobStatusChoices.FAILED, end_time=timezone.now(), error=f"無法加入佇列：{exc}"
        )
        raise
    return job
