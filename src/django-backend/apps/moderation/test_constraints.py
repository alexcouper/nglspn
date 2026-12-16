import pytest
from django.db import IntegrityError, transaction

from apps.moderation.models import ModerationItem, ModerationReason, ModerationStatus
from tests.factories import (
    DiscussionFactory,
    ProjectFactory,
    PublishedArticleFactory,
)


def make_item(**fields) -> ModerationItem:
    fields.setdefault("reason", ModerationReason.NEW_CONTENT)
    return ModerationItem.objects.create(**fields)


def assert_refused(**fields) -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        make_item(**fields)


@pytest.mark.django_db
class TestExactlyOneSubject:
    def test_an_item_with_no_subject_is_refused(self):
        assert_refused()

    def test_an_item_with_two_subjects_is_refused(self):
        assert_refused(project=ProjectFactory(), article=PublishedArticleFactory())

    @pytest.mark.parametrize(
        "subject",
        [
            ("project", ProjectFactory),
            ("article", PublishedArticleFactory),
            ("discussion", DiscussionFactory),
        ],
    )
    def test_each_kind_of_subject_is_accepted_alone(self, subject):
        field, factory = subject

        item = make_item(**{field: factory()})

        assert item.subject_type == field


@pytest.mark.django_db
class TestOneOpenItemPerSubject:
    def test_a_second_open_item_for_the_same_subject_is_refused(self):
        project = ProjectFactory()
        make_item(project=project)

        assert_refused(project=project)

    def test_resolved_items_do_not_count(self):
        project = ProjectFactory()
        make_item(project=project, status=ModerationStatus.ACCEPTED)
        make_item(project=project, status=ModerationStatus.REJECTED)

        make_item(project=project)

        assert ModerationItem.objects.filter(project=project).count() == 3

    def test_open_items_for_different_subjects_coexist(self):
        make_item(project=ProjectFactory())
        make_item(project=ProjectFactory())

        assert ModerationItem.objects.count() == 2
