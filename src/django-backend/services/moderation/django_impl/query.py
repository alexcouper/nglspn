from __future__ import annotations

from math import ceil
from typing import TYPE_CHECKING, Any

from django.contrib.auth import get_user_model
from django.db.models import Count, Q

from apps.articles.models import Article, globally_visible_q
from apps.discussions.models import Discussion, live_q
from apps.moderation.models import ModerationItem, ModerationStatus
from apps.projects.models import Project, ProjectStatus
from apps.users.models import MODERATORS_GROUP
from services.moderation.query_interface import (
    ModerationQueryInterface,
    ModerationUserRow,
    Page,
    Queue,
    SubjectType,
)

from .content import content_keys, open_items_by_subject
from .rows import ITEM_SUBJECT_RELATIONS, build_rows

if TYPE_CHECKING:
    from uuid import UUID

    from django.db.models import QuerySet

    from apps.users.models import User
    from services.moderation.handler_interface import Subject
    from services.moderation.query_interface import ContentFilter, ModerationRow


def subject_lookup(subject: Subject) -> dict[str, Any]:
    """The ModerationItem filter (and create kwargs) naming `subject`."""
    if isinstance(subject, Article):
        return {"article": subject}
    if isinstance(subject, Project):
        return {"project": subject}
    if isinstance(subject, Discussion):
        return {"discussion": subject}
    msg = f"not a moderation subject: {type(subject).__name__}"
    raise TypeError(msg)


# Subjects as loaded for a row: the same relations an item's subject is
# loaded with, from the subject's side.
_SUBJECT_QUERYSETS = {
    SubjectType.ARTICLE: lambda: Article.objects.select_related("author", "project"),
    SubjectType.PROJECT: lambda: Project.objects.select_related("creator"),
    SubjectType.DISCUSSION: lambda: Discussion.objects.select_related(
        "author", "project", "parent"
    ),
}

# "Live" per subject kind, as conditions on a ModerationItem.
_SUBJECT_LIVE = (
    (Q(article__isnull=False) & globally_visible_q("article__"))
    | (Q(project__isnull=False) & Q(project__status=ProjectStatus.APPROVED))
    | (Q(discussion__isnull=False) & live_q("discussion__"))
)
_SUBJECT_HIDDEN = (
    (Q(article__isnull=False) & ~globally_visible_q("article__"))
    | (Q(project__isnull=False) & ~Q(project__status=ProjectStatus.APPROVED))
    | (Q(discussion__isnull=False) & ~live_q("discussion__"))
)

_QUEUE_FILTERS = {
    Queue.FLAGGED: Q(status=ModerationStatus.OPEN) & _SUBJECT_HIDDEN,
    Queue.RECENT: Q(status=ModerationStatus.OPEN) & _SUBJECT_LIVE,
    Queue.RESOLVED: ~Q(status=ModerationStatus.OPEN),
}
_QUEUE_ORDER = {
    Queue.FLAGGED: ("-created_at",),
    Queue.RECENT: ("-created_at",),
    Queue.RESOLVED: ("-resolved_at", "-created_at"),
}


def _paged[T](rows: list[T], *, total: int, page: int, per_page: int) -> Page[T]:
    return Page(
        rows=rows,
        total=total,
        page=page,
        per_page=per_page,
        pages=ceil(total / per_page) if total else 0,
    )


def _users_with_open_counts() -> QuerySet[User]:
    return (
        get_user_model()
        .objects.annotate(
            open_item_count=Count(
                "moderation_items",
                filter=Q(moderation_items__status=ModerationStatus.OPEN),
            )
        )
        .prefetch_related("groups")
    )


def _user_row(user: User) -> ModerationUserRow:
    return ModerationUserRow(
        id=user.id,
        name=user.full_name,
        trust_level=user.trust_level,
        joined_at=user.created_at,
        is_moderator=user.is_moderator,
        open_item_count=user.open_item_count,
    )


class DjangoModerationQuery(ModerationQueryInterface):
    def open_item_for(self, subject: Subject) -> ModerationItem | None:
        return ModerationItem.objects.filter(
            status=ModerationStatus.OPEN, **subject_lookup(subject)
        ).first()

    def history(self, subject: Subject) -> QuerySet[ModerationItem]:
        return (
            ModerationItem.objects.filter(**subject_lookup(subject))
            .exclude(status=ModerationStatus.OPEN)
            .select_related("resolved_by")
            .order_by("-resolved_at", "-created_at")
        )

    def moderators(self) -> QuerySet[User]:
        # The same rule as `User.is_moderator`, as a query.
        return (
            get_user_model()
            .objects.filter(is_active=True)
            .filter(Q(is_superuser=True) | Q(groups__name=MODERATORS_GROUP))
            .distinct()
        )

    def get_subject(
        self, subject_type: SubjectType, subject_id: UUID
    ) -> Subject | None:
        return _SUBJECT_QUERYSETS[subject_type]().filter(pk=subject_id).first()

    def queue(self, queue: Queue, *, page: int, per_page: int) -> Page[ModerationRow]:
        items = ModerationItem.objects.filter(_QUEUE_FILTERS[queue])
        total = items.count()
        offset = (page - 1) * per_page
        page_items = list(
            items.select_related(*ITEM_SUBJECT_RELATIONS).order_by(
                *_QUEUE_ORDER[queue]
            )[offset : offset + per_page]
        )
        rows = build_rows([(item.subject, item) for item in page_items])
        return _paged(rows, total=total, page=page, per_page=per_page)

    def content(
        self, content_filter: ContentFilter, *, page: int, per_page: int
    ) -> Page[ModerationRow]:
        keys_query = content_keys(content_filter)
        total = keys_query.count()
        offset = (page - 1) * per_page
        keys = [
            (SubjectType(key["kind"]), key["id"])
            for key in keys_query[offset : offset + per_page]
        ]
        subjects: dict[tuple[SubjectType, UUID], Subject] = {}
        for kind in {kind for kind, _ in keys}:
            ids = [subject_id for k, subject_id in keys if k == kind]
            for subject in _SUBJECT_QUERYSETS[kind]().filter(pk__in=ids):
                subjects[(kind, subject.pk)] = subject
        open_items = open_items_by_subject(keys)
        rows = build_rows(
            [(subjects[key], open_items.get(key)) for key in keys if key in subjects]
        )
        return _paged(rows, total=total, page=page, per_page=per_page)

    def row_for(self, subject: Subject, item: ModerationItem | None) -> ModerationRow:
        return build_rows([(subject, item)])[0]

    def search_users(
        self, q: str, *, page: int, per_page: int
    ) -> Page[ModerationUserRow]:
        users = _users_with_open_counts()
        for term in q.split():
            users = users.filter(
                Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
                | Q(email__icontains=term)
            )
        total = users.count()
        offset = (page - 1) * per_page
        page_users = users.order_by("-created_at")[offset : offset + per_page]
        rows = [_user_row(user) for user in page_users]
        return _paged(rows, total=total, page=page, per_page=per_page)

    def user_row(self, user_id: UUID) -> ModerationUserRow | None:
        user = _users_with_open_counts().filter(pk=user_id).first()
        return _user_row(user) if user is not None else None
