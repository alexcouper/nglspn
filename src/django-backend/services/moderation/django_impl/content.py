"""The content view: everything published or submitted, decided or not.

A query over the three content tables, not over ModerationItem. They are
merged into one list sorted by `content_edited_at` with a UNION of
(kind, id, content_edited_at) only, so the sort and the page cut happen in the
database; then one page of subjects is loaded, a query per kind.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.db.models import CharField, OuterRef, Q, Subquery, Value

from apps.articles.models import Article, ArticleState, globally_visible_q
from apps.discussions.models import Discussion
from apps.moderation.models import ModerationItem, ModerationStatus
from apps.projects.models import Project, ProjectStatus
from services.moderation.query_interface import ContentState, SubjectType

if TYPE_CHECKING:
    from uuid import UUID

    from django.db.models import Model, QuerySet

    from services.moderation.query_interface import ContentFilter


@dataclass(frozen=True)
class _Kind:
    model: type[Model]
    # Published or submitted: what the view lists at all. Never drafts.
    listed: Q
    live: Q
    author: str
    text_fields: tuple[str, ...]


_ALL = Q()
# Matches nothing: discussions have no hidden state until they gain one.
_NOTHING = Q(pk__in=[])

_KINDS = {
    SubjectType.ARTICLE: _Kind(
        model=Article,
        listed=Q(state=ArticleState.PUBLISHED),
        live=globally_visible_q(),
        author="author",
        text_fields=("title", "body"),
    ),
    SubjectType.PROJECT: _Kind(
        model=Project,
        listed=~Q(status=ProjectStatus.DRAFT),
        live=Q(status=ProjectStatus.APPROVED),
        author="creator",
        text_fields=("title", "tagline", "description", "long_description"),
    ),
    SubjectType.DISCUSSION: _Kind(
        model=Discussion,
        listed=_ALL,
        live=_ALL,
        author="author",
        text_fields=("body",),
    ),
}


def _words_match(fields: tuple[str, ...], text: str) -> Q:
    """Every word of `text` appears in at least one of `fields`."""
    condition = Q()
    for word in text.split():
        any_field = Q()
        for field in fields:
            any_field |= Q(**{f"{field}__icontains": word})
        condition &= any_field
    return condition


def _last_decision_at(kind: SubjectType) -> Subquery:
    return Subquery(
        ModerationItem.objects.filter(**{kind.value: OuterRef("pk")})
        .exclude(status=ModerationStatus.OPEN)
        .order_by("-resolved_at")
        .values("resolved_at")[:1]
    )


def _keys(kind: SubjectType, content_filter: ContentFilter) -> QuerySet:
    spec = _KINDS[kind]
    subjects = spec.model.objects.filter(spec.listed)
    match content_filter.state:
        case ContentState.LIVE:
            subjects = subjects.filter(spec.live)
        case ContentState.HIDDEN:
            hidden = _NOTHING if spec.live is _ALL else ~spec.live
            subjects = subjects.filter(hidden)
        case ContentState.EDITED:
            # A subject never decided has a NULL here, and NULL compares
            # false: never-reviewed content is not "edited since review".
            subjects = subjects.filter(spec.live).filter(
                content_edited_at__gt=_last_decision_at(kind)
            )
    if content_filter.author:
        author_fields = tuple(
            f"{spec.author}__{field}" for field in ("first_name", "last_name", "email")
        )
        subjects = subjects.filter(_words_match(author_fields, content_filter.author))
    if content_filter.q:
        subjects = subjects.filter(_words_match(spec.text_fields, content_filter.q))
    # No ORDER BY inside a UNION part; the merged query sorts.
    return (
        subjects.annotate(kind=Value(kind.value, output_field=CharField()))
        .values("kind", "id", "content_edited_at")
        .order_by()
    )


def content_keys(content_filter: ContentFilter) -> QuerySet:
    """(kind, id, content_edited_at) for every listed subject that passes the
    filter, newest edit first."""
    kinds = (
        [content_filter.subject_type] if content_filter.subject_type else list(_KINDS)
    )
    first, *rest = (_keys(kind, content_filter) for kind in kinds)
    merged = first.union(*rest, all=True) if rest else first
    return merged.order_by("-content_edited_at", "kind", "-id")


def open_items_by_subject(
    keys: list[tuple[SubjectType, UUID]],
) -> dict[tuple[SubjectType, UUID], ModerationItem]:
    ids: dict[SubjectType, list[UUID]] = {}
    for kind, subject_id in keys:
        ids.setdefault(kind, []).append(subject_id)
    condition = Q()
    for kind, kind_ids in ids.items():
        condition |= Q(**{f"{kind.value}_id__in": kind_ids})
    if not condition:
        return {}
    items = ModerationItem.objects.filter(condition, status=ModerationStatus.OPEN)
    found = {}
    for item in items:
        kind = SubjectType(item.subject_type)
        found[(kind, getattr(item, f"{kind.value}_id"))] = item
    return found
