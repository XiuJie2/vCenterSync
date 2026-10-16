from django.db import models


class SyncJobStatusChoices(models.TextChoices):
    PENDING = "pending", "Pending"
    RUNNING = "running", "Running"
    SUCCESS = "success", "Success"
    PARTIAL = "partial", "Completed with errors"
    FAILED = "failed", "Failed"


ACTIVE_JOB_STATUSES = (SyncJobStatusChoices.PENDING, SyncJobStatusChoices.RUNNING)


class SyncJobTriggerChoices(models.TextChoices):
    MANUAL = "manual", "Manual"
    SCHEDULED = "scheduled", "Scheduled"
    API = "api", "API"


class SyncScheduleChoices(models.TextChoices):
    DISABLED = "disabled", "Disabled"
    HOURLY = "hourly", "Hourly"
    EVERY_3H = "every_3h", "Every 3 hours"
    EVERY_6H = "every_6h", "Every 6 hours"
    DAILY = "daily", "Daily"
    WEEKLY = "weekly", "Weekly"


class LogLevelChoices(models.TextChoices):
    INFO = "INFO", "INFO"
    DEBUG = "DEBUG", "DEBUG"
    WARNING = "WARNING", "WARNING"
