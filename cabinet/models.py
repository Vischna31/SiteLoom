from django.conf import settings
from django.db import models


class Organization(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)

    def __str__(self):
        return self.name


class Membership(models.Model):
    ROLE_CHOICES = [
        ("specialist", "Специалист"),
        ("manager", "Руководитель"),
        ("admin", "Администратор"),
        ("lead_expert", "Ведущий эксперт"),
        ("expert", "Эксперт"),
        ("customer", "Заказчик"),
    ]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membership")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="members")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="specialist")


class AuditJob(models.Model):
    STATUS_CHOICES = [
        ("queued", "В очереди"),
        ("running", "Выполняется"),
        ("completed", "Завершён"),
        ("completed_with_gaps", "Завершён с пропусками"),
        ("canceling", "Отменяется"),
        ("canceled", "Отменён"),
        ("failed", "Ошибка"),
    ]
    public_id = models.CharField(max_length=32, unique=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="jobs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    profile_id = models.CharField(max_length=80)
    profile_version = models.CharField(max_length=40)
    engine_version = models.CharField(max_length=20, default="1.0.0")
    target_url = models.CharField(max_length=1200)
    mode = models.CharField(max_length=20, default="crawl")  # crawl | fixture
    fixture_id = models.CharField(max_length=80, blank=True)
    max_pages = models.PositiveIntegerField(default=30)
    max_depth = models.PositiveIntegerField(default=3)
    timeout_sec = models.PositiveIntegerField(default=180)
    respect_robots = models.BooleanField(default=True)
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default="queued")
    cancel_requested = models.BooleanField(default=False)
    pages_fetched = models.PositiveIntegerField(default=0)
    pages_failed = models.PositiveIntegerField(default=0)
    pages_skipped_robots = models.PositiveIntegerField(default=0)
    last_step = models.CharField(max_length=400, blank=True)
    error_detail = models.TextField(blank=True)
    crawl_meta = models.JSONField(default=dict)
    evaluation = models.JSONField(default=dict)
    report = models.JSONField(default=dict)
    previous = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)
    etalon_approved_at = models.DateTimeField(null=True, blank=True)
    etalon_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_etalons",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Snapshot(models.Model):
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE, related_name="snapshots")
    snapshot_id = models.CharField(max_length=40)
    url = models.CharField(max_length=1200)
    sha256 = models.CharField(max_length=64)
    format = models.CharField(max_length=10)
    http_status = models.IntegerField(default=200)
    parse_status = models.CharField(max_length=40, default="ok")
    parser_version = models.CharField(max_length=40, blank=True)
    content_type = models.CharField(max_length=120, blank=True)
    storage_path = models.CharField(max_length=400)
    fetched_at = models.CharField(max_length=40)
    parsed = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("job", "snapshot_id")]


class CriterionResult(models.Model):
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE, related_name="criteria")
    criterion_id = models.CharField(max_length=80)
    title = models.CharField(max_length=200)
    auto_status = models.CharField(max_length=40)
    payload = models.JSONField(default=dict)

    class Meta:
        unique_together = [("job", "criterion_id")]


class ManualDecision(models.Model):
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE, related_name="decisions")
    criterion_id = models.CharField(max_length=80)
    status = models.CharField(max_length=40)
    rationale = models.TextField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    revision = models.PositiveIntegerField(default=1)
    decided_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("job", "criterion_id")]


class DecisionRevision(models.Model):
    decision = models.ForeignKey(ManualDecision, on_delete=models.CASCADE, related_name="history")
    status = models.CharField(max_length=40)
    rationale = models.TextField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    revision = models.PositiveIntegerField()
    decided_at = models.DateTimeField(auto_now_add=True)


class Invite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="invites")
    token_hash = models.CharField(max_length=64, unique=True)
    delivery_token = models.CharField(max_length=128, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_invites",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class IdempotencyRecord(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    key = models.CharField(max_length=80)
    body_hash = models.CharField(max_length=64)
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("organization", "key")]
