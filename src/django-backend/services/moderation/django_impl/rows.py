"""Moderation rows, built from subjects.

The queue builds them from its items' subjects; the content view builds
them from subjects that may never have had an item. Last decisions are read in
one query for a whole page.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Q

from apps.articles.models import Article
from apps.moderation.models import ModerationItem, ModerationStatus
from apps.projects.models import Project, ProjectStatus
from services.articles.summary import derive_summary
from services.moderation.query_interface import (
    Decision,
    ModerationRow,
    RowAuthor,
    RowItem,
    SubjectType,
)

if TYPE_CHECKING:
    from uuid import UUID

    from apps.discussions.models import Discussion
    from apps.users.models import User
    from services.moderation.handler_interface import Subject

EXCERPT_LENGTH = 300

# What a row reads off its subject, as `select_related` paths from an item.
ITEM_SUBJECT_RELATIONS = (
    "article__author",
    "article__project",
    "project__creator",
    "discussion__author",
    "discussion__project",
    "discussion__parent",
)

type SubjectKey = tuple[SubjectType, UUID]


def subject_type_of(subject: Subject) -> SubjectType:
    if isinstance(subject, Article):
        return SubjectType.ARTICLE
    if isinstance(subject, Project):
        return SubjectType.PROJECT
    return SubjectType.DISCUSSION


def build_rows(
    pairs: list[tuple[Subject, ModerationItem | None]],
) -> list[ModerationRow]:
    last = _last_decisions([subject for subject, _ in pairs])
    return [_row(subject, item, last.get(_key(subject))) for subject, item in pairs]


def _key(subject: Subject) -> SubjectKey:
    return subject_type_of(subject), subject.pk


def _last_decisions(subjects: list[Subject]) -> dict[SubjectKey, ModerationItem]:
    ids: dict[SubjectType, list[UUID]] = {kind: [] for kind in SubjectType}
    for subject in subjects:
        ids[subject_type_of(subject)].append(subject.pk)
    condition = Q()
    for kind, kind_ids in ids.items():
        if kind_ids:
            condition |= Q(**{f"{kind.value}_id__in": kind_ids})
    if not condition:
        return {}

    latest: dict[SubjectKey, ModerationItem] = {}
    decisions = (
        ModerationItem.objects.filter(condition)
        .exclude(status=ModerationStatus.OPEN)
        .select_related("resolved_by")
        .order_by("-resolved_at", "-created_at")
    )
    for item in decisions:
        kind = SubjectType(item.subject_type)
        latest.setdefault((kind, getattr(item, f"{kind.value}_id")), item)
    return latest


def _row(
    subject: Subject,
    item: ModerationItem | None,
    last_decision: ModerationItem | None,
) -> ModerationRow:
    if isinstance(subject, Article):
        fields = _article_fields(subject)
    elif isinstance(subject, Project):
        fields = _project_fields(subject)
    else:
        fields = _discussion_fields(subject)
    excerpt = fields.pop("excerpt")
    return ModerationRow(
        type=subject_type_of(subject),
        id=subject.pk,
        title=fields.pop("title") or excerpt,
        excerpt=excerpt,
        author=_author(fields.pop("author")),
        last_decision=_decision(last_decision),
        item=_item(item),
        **fields,
    )


def _article_fields(article: Article) -> dict:
    if article.project_id is not None:
        project = article.project
        container = f"/projects/{project.slug or project.id}"
    else:
        container = f"/users/{article.author_id}"
    return {
        "title": article.title,
        "excerpt": derive_summary(article.body, EXCERPT_LENGTH),
        "body": None,
        "link": f"{container}/articles/{article.slug}",
        "state": article.global_visibility,
        "is_live": article.is_globally_visible,
        "published_at": article.published_at,
        "content_edited_at": article.content_edited_at,
        "author": article.author,
    }


def _project_fields(project: Project) -> dict:
    return {
        "title": project.title,
        "excerpt": derive_summary(
            project.tagline or project.description, EXCERPT_LENGTH
        ),
        "body": None,
        "link": f"/projects/{project.slug or project.id}",
        "state": project.status,
        "is_live": project.status == ProjectStatus.APPROVED,
        "published_at": project.published_at,
        "content_edited_at": project.content_edited_at,
        "author": project.creator,
    }


def _discussion_fields(discussion: Discussion) -> dict:
    project = discussion.project
    return {
        "title": "",
        "excerpt": derive_summary(discussion.body, EXCERPT_LENGTH),
        "body": discussion.body,
        "link": (
            f"/projects/{project.slug or project.id}"
            f"?comment={discussion.id}#discussions"
        ),
        "state": discussion.moderation_state,
        # A visible reply in a hidden thread is hidden too.
        "is_live": discussion.is_live,
        "published_at": discussion.created_at,
        "content_edited_at": discussion.content_edited_at,
        "author": discussion.author,
    }


def _author(user: User | None) -> RowAuthor | None:
    if user is None:
        return None
    return RowAuthor(
        id=user.id,
        name=user.full_name,
        trust_level=user.trust_level,
        joined_at=user.created_at,
    )


def _decision(item: ModerationItem | None) -> Decision | None:
    if item is None:
        return None
    moderator = item.resolved_by
    return Decision(
        status=item.status,
        note=item.note,
        resolved_by_id=moderator.id if moderator else None,
        resolved_by_name=moderator.full_name if moderator else "",
        resolved_at=item.resolved_at,
    )


def _item(item: ModerationItem | None) -> RowItem | None:
    if item is None:
        return None
    return RowItem(
        id=item.id,
        reason=item.reason,
        status=item.status,
        created_at=item.created_at,
    )
