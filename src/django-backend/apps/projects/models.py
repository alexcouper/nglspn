import uuid
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.tags.models import Tag

# Icelandic character transliteration for slugs
ICELANDIC_TRANSLITERATION = {
    "á": "a",
    "ð": "d",
    "é": "e",
    "í": "i",
    "ó": "o",
    "ú": "u",
    "ý": "y",
    "þ": "th",
    "æ": "ae",
    "ö": "o",
    "Á": "A",
    "Ð": "D",
    "É": "E",
    "Í": "I",
    "Ó": "O",
    "Ú": "U",
    "Ý": "Y",
    "Þ": "Th",
    "Æ": "Ae",
    "Ö": "O",
}


def transliterate_icelandic(text: str) -> str:
    """Transliterate Icelandic characters to ASCII equivalents."""
    for icelandic, ascii_equiv in ICELANDIC_TRANSLITERATION.items():
        text = text.replace(icelandic, ascii_equiv)
    return text


class ProjectCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=110, unique=True)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_categories"
        ordering = ["display_order", "name"]
        verbose_name_plural = "project categories"

    def __str__(self) -> str:
        return self.name


class ProjectStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    ICE_BOX = "ice_box", "Ice Box"


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=100, db_index=True, blank=True)
    tagline = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    long_description = models.TextField(max_length=5000, blank=True, null=True)
    website_url = models.URLField(max_length=2083)
    github_url = models.URLField(max_length=2083, blank=True, null=True)
    demo_url = models.URLField(max_length=2083, blank=True, null=True)
    tech_stack = models.JSONField(default=list, blank=True)
    is_featured = models.BooleanField(default=False)
    slug = models.SlugField(max_length=110, unique=True, null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=ProjectStatus.choices,
        default=ProjectStatus.DRAFT,
        db_index=True,
    )
    rejection_reason = models.TextField(blank=True, null=True)
    submission_month = models.CharField(
        max_length=7, blank=True, db_index=True
    )  # YYYY-MM format; blank until publish
    is_community_tipoff = models.BooleanField(default=False, db_index=True)
    is_house_project = models.BooleanField(default=False)
    approved_at = models.DateTimeField(blank=True, null=True)
    published_at = models.DateTimeField(blank=True, null=True)
    # See Article.content_edited_at.
    content_edited_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Foreign Keys
    category = models.ForeignKey(
        ProjectCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="projects",
    )
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="projects",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_projects",
    )

    # Many-to-Many
    tags = models.ManyToManyField(Tag, related_name="projects", blank=True)

    class Meta:
        db_table = "projects"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_house_project"],
                condition=Q(is_house_project=True),
                name="project_house_singleton",
            ),
        ]

    def __str__(self) -> str:
        return self.title

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.is_house_project:
            conflict = Project.objects.filter(is_house_project=True).exclude(pk=self.pk)
            if conflict.exists():
                msg = "Only one Project can have is_house_project=True."
                raise ValidationError(msg)
        super().save(*args, **kwargs)

    def recompute_community_tipoff(self) -> None:
        # Derived from contributor truth: True iff an OWNER contributor is a
        # system user. Saves only when the value would change.
        actual = self.contributors.filter(
            role=ContributorRole.OWNER,
            user__is_system_user=True,
        ).exists()
        if self.is_community_tipoff != actual:
            self.is_community_tipoff = actual
            self.save(update_fields=["is_community_tipoff"])


class ContributorRole(models.TextChoices):
    OWNER = "owner", "Owner"
    TIPSTER = "tipster", "Tipster"


class ProjectContributor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="contributors",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_contributions",
    )
    role = models.CharField(max_length=20, choices=ContributorRole.choices)
    full_edit = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_contributors"
        unique_together = ("project", "user")
        # "owner" < "tipster" lexicographically, so ascending puts OWNER first.
        ordering = ["role", "created_at"]

    def __str__(self) -> str:
        return f"{self.project} - {self.user} ({self.role})"


class ProjectView(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="views",
    )
    viewer_ip = models.GenericIPAddressField()
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_views"
        unique_together = ["project", "viewer_ip"]

    def __str__(self) -> str:
        return f"{self.project} - {self.viewer_ip}"


class UploadStatus(models.TextChoices):
    PENDING = "pending", "Pending Upload"
    UPLOADED = "uploaded", "Uploaded"
    FAILED = "failed", "Upload Failed"


class ImageQuerySet(models.QuerySet):
    def uploaded(self) -> "ImageQuerySet":
        """Rows whose object actually exists in storage.

        A row is created `PENDING` before the client PUTs to S3 and nothing
        deletes it when that PUT fails, so "a linked image" and "an image that
        will render" are different sets. Anything that picks an image for
        display goes through here (or `Image.is_uploaded`, its in-memory
        twin for prefetched relations) so the rule has one home.
        """
        return self.filter(upload_status=UploadStatus.UPLOADED)


class Image(models.Model):
    """An uploaded image: a project's, an article's, or both.

    A project article's images carry both links so they share the project's
    storage prefix and variant pipeline; an author-owned article's images have
    no project at all. The check constraint below is what rules out a row with
    neither owner — such a row would belong to nothing and never be reaped.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="images",
    )
    # Article uploads on a project live on the project so they share the storage
    # and variant pipeline, but they describe an article rather than the
    # project, so they stay out of the project's galleries, cover-image picks
    # and image cap. "Is this an article image" is this link being set — there
    # is no separate flag that could disagree with it. CASCADE, not SET_NULL: an
    # unlinked article image is indistinguishable from a project one and would
    # surface in the gallery.
    article = models.ForeignKey(
        "articles.Article",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="images",
    )

    # Storage details
    storage_key = models.CharField(max_length=500)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    file_size = models.PositiveIntegerField()

    # Image metadata
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)

    is_main = models.BooleanField(default=False)
    is_icon = models.BooleanField(default=False)
    is_hero = models.BooleanField(default=False)
    is_usage = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    # Upload status tracking
    upload_status = models.CharField(
        max_length=20,
        choices=UploadStatus.choices,
        default=UploadStatus.PENDING,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    uploaded_at = models.DateTimeField(null=True, blank=True)

    objects = ImageQuerySet.as_manager()

    class Meta:
        db_table = "images"
        ordering = ["display_order", "created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(project__isnull=False) | Q(article__isnull=False),
                name="images_project_or_article",
            ),
        ]

    def __str__(self) -> str:
        owner = self.project.title if self.project_id else f"article {self.article_id}"
        return f"{owner} - {self.original_filename}"

    @property
    def is_uploaded(self) -> bool:
        """In-memory form of `ImageQuerySet.uploaded()`.

        For callers holding a prefetched relation, where filtering in the
        database would throw the prefetch away.
        """
        return self.upload_status == UploadStatus.UPLOADED

    @property
    def url(self) -> str:
        """Public URL. Says nothing about whether the object is there —
        see `is_uploaded`.
        """
        return f"{settings.S3_PUBLIC_URL_BASE}/{self.storage_key}"


class VariantSize(models.TextChoices):
    THUMB = "thumb", "Thumb (384w)"
    MEDIUM = "medium", "Medium (768w)"
    LARGE = "large", "Large (1536w)"


VARIANT_SIZE_WIDTHS: dict[str, int] = {
    VariantSize.THUMB: 384,
    VariantSize.MEDIUM: 768,
    VariantSize.LARGE: 1536,
}


class ImageVariant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ForeignKey(
        Image,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    size = models.CharField(max_length=20, choices=VariantSize.choices)
    storage_key = models.CharField(max_length=500)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    file_size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_image_variants"
        unique_together = ("image", "size")

    def __str__(self) -> str:
        return f"{self.image.original_filename} - {self.size}"

    @property
    def url(self) -> str:
        """Returns the public CDN URL for this variant."""
        return f"{settings.S3_PUBLIC_URL_BASE}/{self.storage_key}"


class OrphanedStorageObject(models.Model):
    """A storage key whose owning row is gone.

    Written by a `pre_delete` receiver (`apps/projects/signals.py`) rather than
    by each delete path, because `Image` rows disappear by cascade from
    `Article` and `Project` as well as by explicit deletion, and a caller that
    forgets is exactly how the keys were lost in the first place. The receiver
    runs inside Django's deletion transaction, so the tombstone and the row
    deletion commit or roll back together.

    Drained by `HANDLERS.images.sweep_orphaned_objects()`.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    storage_key = models.CharField(max_length=500, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "orphaned_storage_objects"
        indexes = [models.Index(fields=["attempts", "created_at"])]

    def __str__(self) -> str:
        return self.storage_key


class CompetitionStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTING_APPLICATIONS = "accepting_applications", "Accepting Applications"
    VOTING = "voting", "Voting"
    CLOSED = "closed", "Closed"


def competition_image_path(instance: "Competition", filename: str) -> str:
    """Generate upload path for competition images."""
    return f"{instance.id}/{filename}"


EVERYONE_REVIEWER_GROUP_NAME = "Everyone"


class ReviewerGroup(models.Model):
    """The people who may review a competition.

    Membership is all a group decides. Whether a member may review right now
    also depends on the competition being in voting and on the member's
    account being active and human — see `services.review`.
    """

    name = models.CharField(max_length=100, unique=True)
    # A flag rather than a membership row per user: stored rows would need
    # every way of creating a user to remember to add one, and forgetting a
    # step is what this model exists to stop.
    includes_all_users = models.BooleanField(default=False)
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="reviewer_groups",
    )

    class Meta:
        db_table = "reviewer_groups"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


def everyone_reviewer_group_id() -> int:
    # get_or_create rather than get: the seed migration's row is gone from a
    # flushed test database, and a competition must still be creatable there.
    group, _ = ReviewerGroup.objects.get_or_create(
        name=EVERYONE_REVIEWER_GROUP_NAME,
        defaults={"includes_all_users": True},
    )
    return group.pk


class Competition(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, db_index=True)
    slug = models.SlugField(max_length=110, unique=True, blank=True)
    start_date = models.DateField()
    submission_deadline = models.DateField()
    voting_end_date = models.DateField(null=True, blank=True)
    quote = models.TextField(blank=True, null=True)
    prize_amount = models.IntegerField(default=50000, null=True, blank=True)
    image = models.ImageField(upload_to=competition_image_path, blank=True, null=True)
    image_wide = models.ImageField(
        upload_to=competition_image_path, blank=True, null=True
    )
    image_wide_winner = models.ImageField(
        upload_to=competition_image_path, blank=True, null=True
    )
    # A competition belongs to a run of competitions. Entry exclusivity is
    # scoped to the series: one entry per project per series, so a project that
    # ran in a monthly round is still free to enter an occasional one-off.
    # Defaults to "monthly" so a competition created without stating a series
    # is treated as part of the recurring round — the safe way to be wrong.
    entry_series = models.SlugField(max_length=50, default="monthly", db_index=True)
    projects = models.ManyToManyField(
        Project,
        through="CompetitionEntry",
        related_name="competitions",
        blank=True,
    )
    winner = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="won_competitions",
    )
    # When the winner was announced. Assigning a winner otherwise records no
    # time at all — it only flips `status` to CLOSED. Set on the first
    # assignment and left alone afterwards, so editing a competition years later
    # doesn't re-date the announcement.
    winner_announced_at = models.DateTimeField(null=True, blank=True)
    reviewer_group = models.ForeignKey(
        ReviewerGroup,
        on_delete=models.PROTECT,
        default=everyone_reviewer_group_id,
        related_name="competitions",
    )
    status = models.CharField(
        max_length=30,
        choices=CompetitionStatus.choices,
        default=CompetitionStatus.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "competitions"
        ordering = ["-start_date"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            self.slug = slugify(transliterate_icelandic(self.name))
        if self.winner is not None and self.pk:
            try:
                old = Competition.objects.get(pk=self.pk)
                if old.winner_id != self.winner_id:
                    self.status = CompetitionStatus.CLOSED
            except Competition.DoesNotExist:
                self.status = CompetitionStatus.CLOSED
        elif self.winner is not None:
            self.status = CompetitionStatus.CLOSED
        self._stamp_winner_announced_at(kwargs)
        super().save(*args, **kwargs)

    def _stamp_winner_announced_at(self, save_kwargs: dict[str, Any]) -> None:
        """Set the announcement time on first assignment; clear it on removal.

        Deliberately not moved when the winner changes: the announcement is
        dated to when it happened, not to when it was last corrected.
        """
        if self.winner_id is None:
            new_value = None
        elif self.winner_announced_at is None:
            new_value = timezone.now()
        else:
            return

        self.winner_announced_at = new_value
        # A caller passing update_fields would otherwise drop this write.
        update_fields = save_kwargs.get("update_fields")
        if update_fields is not None:
            save_kwargs["update_fields"] = {*update_fields, "winner_announced_at"}

    @property
    def image_url(self) -> str | None:
        """Returns the public URL for the competition image."""
        if self.image:
            return self.image.url
        return None

    @property
    def image_wide_url(self) -> str | None:
        """Returns the public URL for the wide competition image."""
        if self.image_wide:
            return self.image_wide.url
        return None

    @property
    def image_wide_winner_url(self) -> str | None:
        """Returns the public URL for the wide competition-with-winner image."""
        if self.image_wide_winner:
            return self.image_wide_winner.url
        return None


class EntrySource(models.TextChoices):
    MANUAL = "manual", "Entered by contributor"
    ADMIN = "admin", "Added by admin"
    BACKFILL = "backfill", "Backfilled"


class CompetitionEntry(models.Model):
    """A project's presence in a competition, and how it got there.

    The `through` model of `Competition.projects` rather than an audit log
    beside it: one row means membership and its provenance cannot diverge.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    competition = models.ForeignKey(
        Competition,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="competition_entries",
    )
    # Not auto_now_add: the backfill writes real historical timestamps rather
    # than stamping every pre-existing entry with the deploy time.
    entered_at = models.DateTimeField(default=timezone.now)
    entered_via = models.CharField(max_length=20, choices=EntrySource.choices)
    # Nullable: backfilled rows have no user to point at, and deleting an
    # account must not delete a round's history.
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="competition_entries",
    )

    class Meta:
        db_table = "competition_entries"
        unique_together = ("competition", "project")
        ordering = ["-entered_at"]

    def __str__(self) -> str:
        return f"{self.project} in {self.competition}"


class ReviewStatus(models.TextChoices):
    IN_PROGRESS = "in_progress", "In Progress"
    COMPLETED = "completed", "Completed"


class CompetitionReviewer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="competition_assignments",
    )
    competition = models.ForeignKey(
        Competition,
        on_delete=models.CASCADE,
        related_name="reviewers",
    )
    status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.IN_PROGRESS,
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "competition_reviewers"
        unique_together = ("user", "competition")

    def __str__(self) -> str:
        return f"{self.user} - {self.competition}"


class ProjectRanking(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_rankings",
    )
    competition = models.ForeignKey(
        Competition,
        on_delete=models.CASCADE,
        related_name="project_rankings",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="rankings",
    )
    position = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_rankings"
        unique_together = [
            ("reviewer", "competition", "project"),
            ("reviewer", "competition", "position"),
        ]
        ordering = ["position"]

    def __str__(self) -> str:
        return f"{self.reviewer} - {self.project} #{self.position}"
