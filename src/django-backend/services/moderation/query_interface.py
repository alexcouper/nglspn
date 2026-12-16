from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django.db.models import QuerySet

    from apps.moderation.models import ModerationItem
    from apps.users.models import User
    from services.moderation.handler_interface import Subject


class ModerationQueryInterface(ABC):
    @abstractmethod
    def open_item_for(self, subject: Subject) -> ModerationItem | None: ...

    @abstractmethod
    def history(self, subject: Subject) -> QuerySet[ModerationItem]:
        """The subject's resolved items, newest first."""

    @abstractmethod
    def moderators(self) -> QuerySet[User]:
        """Every active user who can work the queue."""
