from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from django.db.models import QuerySet

    from apps.moderation.models import ModerationItem
    from apps.users.models import User
    from services.moderation.handler_interface import Subject


class SubjectType(StrEnum):
    ARTICLE = "article"
    DISCUSSION = "discussion"
    PROJECT = "project"


class Queue(StrEnum):
    # Open items whose subject is hidden until a moderator accepts it.
    FLAGGED = "flagged"
    # Open items whose subject is already live.
    RECENT = "recent"
    RESOLVED = "resolved"


class ContentState(StrEnum):
    LIVE = "live"
    HIDDEN = "hidden"
    # Live, and changed by its author after the last decision on it.
    EDITED = "edited"


@dataclass(frozen=True)
class ContentFilter:
    """The content view's filters. Empty or None means "any"."""

    subject_type: SubjectType | None = None
    state: ContentState | None = None
    # Matched, word by word, against the author's name and email.
    author: str = ""
    # Matched, word by word, against title and body.
    q: str = ""


@dataclass(frozen=True)
class RowAuthor:
    id: UUID
    name: str
    trust_level: str
    joined_at: datetime


@dataclass(frozen=True)
class Decision:
    status: str
    note: str
    resolved_by_id: UUID | None
    resolved_by_name: str
    resolved_at: datetime | None


@dataclass(frozen=True)
class RowItem:
    """The queue item a row stands for: the open one, or in the Resolved tab
    the resolved one."""

    id: UUID
    reason: str
    status: str
    created_at: datetime


@dataclass(frozen=True)
class ModerationRow:
    """Enough about one subject to judge it without opening it. Built from the
    subject, so the queue and the content view share it."""

    type: SubjectType
    id: UUID
    title: str
    excerpt: str
    # A discussion's whole text, which a moderator reads in the row: it has no
    # page of its own. None for articles and projects.
    body: str | None
    link: str
    # The subject's own state field: an article's `global_visibility`, a
    # project's `status`, a discussion's `moderation_state`.
    state: str
    is_live: bool
    published_at: datetime | None
    content_edited_at: datetime
    author: RowAuthor | None
    last_decision: Decision | None
    item: RowItem | None


@dataclass(frozen=True)
class ModerationUserRow:
    id: UUID
    name: str
    trust_level: str
    joined_at: datetime
    is_moderator: bool
    open_item_count: int


@dataclass(frozen=True)
class Page[T]:
    rows: list[T]
    total: int
    page: int
    per_page: int
    pages: int


class ModerationQueryInterface(ABC):
    @abstractmethod
    def open_item_for(self, subject: Subject) -> ModerationItem | None: ...

    @abstractmethod
    def history(self, subject: Subject) -> QuerySet[ModerationItem]:
        """The subject's resolved items, newest first."""

    @abstractmethod
    def moderators(self) -> QuerySet[User]:
        """Every active user who can work the queue."""

    @abstractmethod
    def get_subject(
        self, subject_type: SubjectType, subject_id: UUID
    ) -> Subject | None:
        """The subject, loaded for `row_for`, or None if there is none."""

    @abstractmethod
    def queue(self, queue: Queue, *, page: int, per_page: int) -> Page[ModerationRow]:
        """One page of a queue tab, newest item first; Resolved by newest
        decision."""

    @abstractmethod
    def content(
        self, content_filter: ContentFilter, *, page: int, per_page: int
    ) -> Page[ModerationRow]:
        """One page of everything published or submitted (never drafts),
        newest `content_edited_at` first. Each row stands for its subject's
        open item, if it has one."""

    @abstractmethod
    def row_for(self, subject: Subject, item: ModerationItem | None) -> ModerationRow:
        """The row for one subject, standing for `item`."""

    @abstractmethod
    def search_users(
        self, q: str, *, page: int, per_page: int
    ) -> Page[ModerationUserRow]:
        """Users matching `q` on name or email, with their open-item count.
        An empty `q` lists the newest accounts."""

    @abstractmethod
    def user_row(self, user_id: UUID) -> ModerationUserRow | None: ...
