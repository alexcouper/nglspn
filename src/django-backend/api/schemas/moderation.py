from datetime import datetime
from typing import Literal
from uuid import UUID

from ninja import Field, Schema

TrustLevelValue = Literal["distrusted", "assumed", "trusted"]


class ModerationAuthor(Schema):
    id: UUID
    name: str
    trust_level: TrustLevelValue
    joined_at: datetime


class ModerationDecision(Schema):
    status: Literal["accepted", "rejected"]
    note: str
    resolved_by_id: UUID | None
    resolved_by_name: str
    resolved_at: datetime | None


class ModerationRowItem(Schema):
    id: UUID
    reason: str
    status: Literal["open", "accepted", "rejected"]
    created_at: datetime


class ModerationRowResponse(Schema):
    """One subject in the queue or the content view."""

    type: Literal["article", "discussion", "project"]
    id: UUID
    title: str
    excerpt: str
    body: str | None
    link: str
    state: str
    is_live: bool
    published_at: datetime | None
    content_edited_at: datetime
    author: ModerationAuthor | None
    last_decision: ModerationDecision | None
    item: ModerationRowItem | None


class ModerationQueueResponse(Schema):
    rows: list[ModerationRowResponse]
    total: int
    page: int
    per_page: int
    pages: int


class RejectRequest(Schema):
    note: str = Field(default="", max_length=2000)
    distrust_author: bool = False


class ModerationHistoryEntry(Schema):
    id: UUID
    reason: str
    status: Literal["accepted", "rejected"]
    note: str
    resolved_by_id: UUID | None
    resolved_by_name: str
    resolved_at: datetime | None
    created_at: datetime


class ModerationUserResponse(Schema):
    id: UUID
    name: str
    trust_level: TrustLevelValue
    joined_at: datetime
    is_moderator: bool
    open_item_count: int


class ModerationUserListResponse(Schema):
    rows: list[ModerationUserResponse]
    total: int
    page: int
    per_page: int
    pages: int


class TrustLevelRequest(Schema):
    trust_level: TrustLevelValue
