"""Moderation: the queue, decisions on subjects, and user trust levels.

Every route answers 404 to anyone but a moderator (`require_moderator`), so
the routes reveal nothing to anyone else. Decisions are keyed by subject, not
by queue item, so they work for content that never had an item.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal
from uuid import UUID  # noqa: TC003 - needed at runtime for ninja path params

from django.http import HttpRequest
from ninja import Query, Router

from api.auth.security import auth, require_moderator
from api.schemas.article import ArticleOut
from api.schemas.errors import Error
from api.schemas.moderation import (
    ModerationHistoryEntry,
    ModerationQueueResponse,
    ModerationRowResponse,
    ModerationUserListResponse,
    ModerationUserResponse,
    RejectRequest,
    TrustLevelRequest,
)
from apps.articles.models import ArticleState
from services import HANDLERS, REPO
from services.moderation.exceptions import (
    NotModeratableError,
    UnsupportedSubjectError,
)
from services.moderation.query_interface import (
    ContentFilter,
    ContentState,
    Queue,
    SubjectType,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from apps.moderation.models import ModerationItem
    from apps.users.models import User
    from services.moderation.handler_interface import Subject
    from services.moderation.query_interface import ModerationRow, ModerationUserRow

router = Router(tags=["Moderation"])

QueueName = Literal["flagged", "recent", "resolved"]
ContentStateName = Literal["live", "hidden", "edited"]
SubjectTypeName = Literal["article", "discussion", "project"]

_MAX_PER_PAGE = 100
_SUBJECT_NOT_FOUND = (404, {"detail": "Not found"})

type ErrorResponse = tuple[int, dict[str, str]]

_DECISION_RESPONSES = {
    200: ModerationRowResponse,
    400: Error,
    401: Error,
    404: Error,
    422: Error,
}


def _page_bounds(page: int, per_page: int) -> tuple[int, int]:
    return max(page, 1), min(max(per_page, 1), _MAX_PER_PAGE)


def _subject_or_404(subject_type: str, subject_id: UUID) -> Subject | ErrorResponse:
    subject = REPO.moderation.get_subject(SubjectType(subject_type), subject_id)
    if subject is None:
        return _SUBJECT_NOT_FOUND
    return subject


def _decide(
    request: HttpRequest,
    subject_type: str,
    subject_id: UUID,
    decide: Callable[[Subject, User], ModerationItem],
) -> ModerationRow | ErrorResponse:
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    subject = _subject_or_404(subject_type, subject_id)
    if isinstance(subject, tuple):
        return subject
    try:
        item = decide(subject, moderator)
    except UnsupportedSubjectError as exc:
        return 400, {"detail": str(exc)}
    except NotModeratableError as exc:
        return 422, {"detail": str(exc)}
    # Re-read: the decision changed the subject's state, and possibly its
    # author's trust level.
    fresh = REPO.moderation.get_subject(SubjectType(subject_type), subject_id)
    return REPO.moderation.row_for(fresh, item)


def _history_entry(item: ModerationItem) -> dict:
    moderator = item.resolved_by
    return {
        "id": item.id,
        "reason": item.reason,
        "status": item.status,
        "note": item.note,
        "resolved_by_id": moderator.id if moderator else None,
        "resolved_by_name": moderator.full_name if moderator else "",
        "resolved_at": item.resolved_at,
        "created_at": item.created_at,
    }


@router.get(
    "/items",
    response={200: ModerationQueueResponse, 401: Error, 404: Error},
    auth=auth,
)
def list_items(
    request: HttpRequest,
    queue: QueueName = Query("flagged"),
    page: int = Query(1),
    per_page: int = Query(20),
) -> object:
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    page, per_page = _page_bounds(page, per_page)
    return REPO.moderation.queue(Queue(queue), page=page, per_page=per_page)


@router.get(
    "/content",
    response={200: ModerationQueueResponse, 401: Error, 404: Error},
    auth=auth,
)
def list_content(
    request: HttpRequest,
    type: SubjectTypeName | None = Query(None),  # noqa: A002 - the API's name
    state: ContentStateName | None = Query(None),
    author: str = Query(""),
    q: str = Query(""),
    page: int = Query(1),
    per_page: int = Query(20),
) -> object:
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    page, per_page = _page_bounds(page, per_page)
    content_filter = ContentFilter(
        subject_type=SubjectType(type) if type else None,
        state=ContentState(state) if state else None,
        author=author.strip(),
        q=q.strip(),
    )
    return REPO.moderation.content(content_filter, page=page, per_page=per_page)


@router.get(
    "/article/{article_id}",
    response={200: ArticleOut, 401: Error, 404: Error},
    auth=auth,
)
def get_article(request: HttpRequest, article_id: UUID) -> object:
    """An article in full, hidden or not, for a moderator to read before
    deciding. The public by-slug routes are fetched without a token, so they
    404 on a hidden article. Drafts are not a moderator's business."""
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    article = REPO.articles.get_by_id(article_id)
    if article is None or article.state != ArticleState.PUBLISHED:
        return 404, {"detail": "Article not found"}
    return article


@router.post(
    "/{subject_type}/{subject_id}/accept",
    response=_DECISION_RESPONSES,
    auth=auth,
)
def accept(
    request: HttpRequest, subject_type: SubjectTypeName, subject_id: UUID
) -> object:
    return _decide(
        request,
        subject_type,
        subject_id,
        lambda subject, moderator: HANDLERS.moderation.accept(subject, moderator),
    )


@router.post(
    "/{subject_type}/{subject_id}/reject",
    response=_DECISION_RESPONSES,
    auth=auth,
)
def reject(
    request: HttpRequest,
    subject_type: SubjectTypeName,
    subject_id: UUID,
    payload: RejectRequest,
) -> object:
    return _decide(
        request,
        subject_type,
        subject_id,
        lambda subject, moderator: HANDLERS.moderation.reject(
            subject,
            moderator,
            payload.note,
            distrust_author=payload.distrust_author,
        ),
    )


@router.get(
    "/{subject_type}/{subject_id}/history",
    response={200: list[ModerationHistoryEntry], 401: Error, 404: Error},
    auth=auth,
)
def history(
    request: HttpRequest, subject_type: SubjectTypeName, subject_id: UUID
) -> object:
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    subject = _subject_or_404(subject_type, subject_id)
    if isinstance(subject, tuple):
        return subject
    return [_history_entry(item) for item in REPO.moderation.history(subject)]


@router.get(
    "/users",
    response={200: ModerationUserListResponse, 401: Error, 404: Error},
    auth=auth,
)
def list_users(
    request: HttpRequest,
    q: str = Query(""),
    page: int = Query(1),
    per_page: int = Query(20),
) -> object:
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    page, per_page = _page_bounds(page, per_page)
    return REPO.moderation.search_users(q.strip(), page=page, per_page=per_page)


@router.put(
    "/users/{user_id}/trust",
    response={200: ModerationUserResponse, 401: Error, 404: Error},
    auth=auth,
)
def set_trust_level(
    request: HttpRequest, user_id: UUID, payload: TrustLevelRequest
) -> ModerationUserRow | ErrorResponse:
    moderator = require_moderator(request.auth)
    if isinstance(moderator, tuple):
        return moderator
    if REPO.moderation.user_row(user_id) is None:
        return 404, {"detail": "User not found"}
    HANDLERS.moderation.set_trust_level(user_id, payload.trust_level)
    return REPO.moderation.user_row(user_id)
