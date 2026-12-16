from datetime import UTC, date, datetime, timedelta

import factory
import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone

from apps.articles.models import (
    Article,
    ArticleGlobalVisibility,
    ArticleSource,
    ArticleState,
)
from apps.discussions.models import Discussion
from apps.emails.models import BroadcastEmail, BroadcastEmailImage
from apps.follows.models import PERSONAL_CHANNEL_NAME, Channel, Follow, FollowedChannel
from apps.notifications.models import Notification, NotificationCadence
from apps.projects.models import (
    Competition,
    CompetitionEntry,
    CompetitionReviewer,
    CompetitionStatus,
    ContributorRole,
    EntrySource,
    Image,
    Project,
    ProjectCategory,
    ProjectContributor,
    ProjectRanking,
    ProjectStatus,
    ReviewerGroup,
    ReviewStatus,
)
from apps.tags.models import Tag, TagCategory, TagStatus
from apps.users.models import (
    MODERATORS_GROUP,
    EmailVerificationCode,
    IdentityVerifier,
    PasswordResetCode,
    UserAvatar,
)
from services.users.django_impl.query import BROADCAST_CHANNEL_BY_EMAIL_TYPE

User = get_user_model()


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    kennitala = factory.Sequence(lambda n: f"{n:010d}")
    first_name = factory.Faker("first_name")
    last_name = factory.Faker("last_name")
    # Past onboarding by default, so the API's onboarding gate lets them in.
    # Tests about an unverified user say so.
    is_verified = True
    identity_verified_at = factory.LazyFunction(timezone.now)
    identity_verified_by = IdentityVerifier.STAFF
    is_active = True

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        password = kwargs.pop("password", "testpassword123")
        user = super()._create(model_class, *args, **kwargs)
        user.set_password(password)
        user.save()
        return user


def make_moderator(**kwargs):
    """A user in the `moderators` group. The group is created on demand because
    transactional tests flush the row the data migration made."""
    user = UserFactory(**kwargs)
    group, _ = Group.objects.get_or_create(name=MODERATORS_GROUP)
    user.groups.add(group)
    return user


def make_refresh_token(
    user,
    *,
    issued_ago=timedelta(0),
    logged_in_ago=None,
    without=(),
):
    """A refresh token as it would look had it been minted `issued_ago` ago.

    `logged_in_ago` backdates the password login the session started with
    (default: the same moment the token was issued). `without` names claims to
    leave out.
    """
    now = datetime.now(tz=UTC)
    issued = now - issued_ago
    logged_in = issued if logged_in_ago is None else now - logged_in_ago
    payload = {
        "user_id": str(user.id),
        "exp": issued + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        "iat": issued,
        "type": "refresh",
        "auth_time": int(logged_in.timestamp()),
        "pwv": user.get_session_auth_hash(),
    }
    for claim in without:
        del payload[claim]
    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


class TagCategoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TagCategory

    name = factory.Sequence(lambda n: f"Category {n}")
    slug = factory.Sequence(lambda n: f"category-{n}")
    description = factory.Faker("sentence")
    display_order = factory.Sequence(lambda n: n)
    is_active = True


class TagFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Tag

    name = factory.Sequence(lambda n: f"Tag {n}")
    slug = factory.Sequence(lambda n: f"tag-{n}")
    description = factory.Faker("sentence")
    color = "#FF5733"
    category = factory.SubFactory(TagCategoryFactory)
    status = TagStatus.APPROVED


class ProjectCategoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ProjectCategory

    name = factory.Sequence(lambda n: f"Category {n}")
    slug = factory.Sequence(lambda n: f"cat-{n}")
    display_order = factory.Sequence(lambda n: n)


class ProjectFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Project
        skip_postgeneration_save = True

    title = factory.Faker("company")
    tagline = factory.Faker("catch_phrase")
    description = factory.Faker("paragraph")
    website_url = factory.Faker("url")
    status = ProjectStatus.PENDING
    submission_month = factory.LazyFunction(lambda: "2025-01")

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        # Accept `owner=` as a concept-level alias for `creator=` so existing
        # tests keep reading naturally after the field rename. `creator` is not
        # a class-level SubFactory because that would always populate kwargs and
        # mask the "passed both" case below.
        owner_passed = "owner" in kwargs
        creator_passed = "creator" in kwargs
        if owner_passed and creator_passed:
            msg = "ProjectFactory: pass either creator= or owner=, not both"
            raise TypeError(msg)
        if owner_passed:
            kwargs["creator"] = kwargs.pop("owner")
        elif not creator_passed:
            kwargs["creator"] = UserFactory()
        return super()._create(model_class, *args, **kwargs)

    @factory.post_generation
    def tags(self, create, extracted, **kwargs) -> None:
        if not create or not extracted:
            return
        self.tags.add(*extracted)

    @factory.post_generation
    def _contributor(self, create, extracted, **kwargs) -> None:
        # Mirror the production invariant: every project has at least one
        # OWNER contributor with full_edit. Tests that need a different shape
        # can pass `_contributor=False` and add their own rows.
        if not create or extracted is False or self.creator_id is None:
            return
        ProjectContributor.objects.get_or_create(
            project=self,
            user=self.creator,
            defaults={"role": ContributorRole.OWNER, "full_edit": True},
        )


class ChannelFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Channel
        # Project creation auto-seeds an "Updates" channel via post_save —
        # use get_or_create so `ChannelFactory(project=p, name="Updates")`
        # returns the existing seeded row instead of raising on the
        # (project, name) unique constraint.
        django_get_or_create = ("project", "name")

    project = factory.SubFactory(ProjectFactory)
    name = factory.Sequence(lambda n: f"Channel {n}")


def ensure_house_project() -> Project:
    """Return the singleton house project, creating it if absent.

    The DB enforces a single is_house_project row, so tests that need several
    house followers share one project. The creator is made *before* the house
    exists, so the auto-follow signal does not subscribe them — keeping them
    out of broadcast recipient sets.
    """
    house = Project.objects.filter(is_house_project=True).first()
    if house is not None:
        return house
    creator = UserFactory()
    return ProjectFactory(is_house_project=True, owner=creator)


def make_followed_channel(user, project, channel) -> FollowedChannel:
    """Idempotent helper: ensure `user` follows `project` and `channel`."""
    follow, _ = Follow.objects.get_or_create(user=user, project=project)
    fc, _ = FollowedChannel.objects.get_or_create(follow=follow, channel=channel)
    return fc


def personal_channel(user) -> Channel:
    """The one channel `user` owns, as `HANDLERS.articles.publish` creates it."""
    channel, _ = Channel.objects.get_or_create(owner=user, name=PERSONAL_CHANNEL_NAME)
    return channel


def follow_user(follower, followed) -> Follow:
    """Idempotent: `follower` follows the person `followed`.

    Writes the Follow row only; the channel row, if the person has a channel,
    is the handler's job (`HANDLERS.follows.follow_user`) or the signal's.
    """
    follow, _ = Follow.objects.get_or_create(user=follower, followed_user=followed)
    return follow


def make_house_channel_follower(channel_name: str, **user_kwargs):
    """Create a user following `channel_name` on the house project.

    The collapsed model: existence of the FollowedChannel row IS the follow.
    Callers that previously passed `email_enabled=False` should instead delete
    the row (or set `article_email_frequency='never'` on the user, when the
    opt-out is global).
    """
    house = ensure_house_project()
    channel, _ = Channel.objects.get_or_create(project=house, name=channel_name)
    user = UserFactory(**user_kwargs)
    make_followed_channel(user, house, channel)
    return user


def make_broadcast_follower(email_type: str, **user_kwargs):
    """Create a user the `email_type` broadcast resolver will select.

    Only live broadcast types are resolvable; `platform_updates` was retired in
    merge-product-updates-into-updates and raises KeyError here by design.
    """
    return make_house_channel_follower(
        BROADCAST_CHANNEL_BY_EMAIL_TYPE[email_type], **user_kwargs
    )


class DiscussionFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Discussion

    project = factory.SubFactory(ProjectFactory)
    author = factory.SubFactory(UserFactory)
    body = factory.Faker("paragraph")
    parent = None


class NotificationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Notification

    recipient = factory.SubFactory(UserFactory)
    discussion = factory.SubFactory(DiscussionFactory)
    email_cadence = NotificationCadence.IMMEDIATE


class ImageFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Image

    project = factory.SubFactory(ProjectFactory)
    storage_key = factory.Sequence(lambda n: f"projects/images/{n}.jpg")
    original_filename = factory.Sequence(lambda n: f"image_{n}.jpg")
    content_type = "image/jpeg"
    file_size = 1024
    upload_status = "uploaded"


class UserAvatarFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = UserAvatar

    user = factory.SubFactory(UserFactory)
    storage_key = factory.Sequence(lambda n: f"avatars/{n}/avatar.jpg")
    content_type = "image/jpeg"
    file_size = 1024
    upload_status = "uploaded"


def give_avatar(user, **kwargs: object) -> UserAvatar:
    """Make `user` an uploaded avatar and point `user.avatar` at it."""
    avatar = UserAvatarFactory(user=user, **kwargs)
    user.avatar = avatar
    user.save(update_fields=["avatar"])
    return avatar


class ArticleFactory(factory.django.DjangoModelFactory):
    """Draft article on the project's "Updates" channel by the project creator.

    Sub-attributes default off the project so common cases work with no
    explicit args: `ArticleFactory()` is a publishable draft. Pass any of
    project, channel, author to override.

    No listing image by default — an article needs none, and an image cannot be
    linked to an article that does not exist yet. Use `article_image()` for one.
    """

    class Meta:
        model = Article

    project = factory.SubFactory(ProjectFactory)
    channel = factory.LazyAttribute(
        lambda a: ChannelFactory(project=a.project, name="Updates")
    )
    author = factory.LazyAttribute(lambda a: a.project.creator)
    title = "Hello world"
    body = "A solid body of text"
    source = ArticleSource.INTERNAL
    state = ArticleState.DRAFT


def article_image(article: Article, **kwargs: object) -> Image:
    """An image uploaded for `article`: on its project, or on the article alone
    for an author-owned one."""
    return ImageFactory(project=article.project, article=article, **kwargs)


class AuthorArticleFactory(ArticleFactory):
    """A draft article owned by its author: no project, no channel.

    Publishing through `HANDLERS.articles.publish` attaches the author's
    personal channel; `PublishedAuthorArticleFactory` fakes that for tests that
    only need the row.
    """

    project = None
    channel = None
    author = factory.SubFactory(UserFactory)


class PublishedAuthorArticleFactory(AuthorArticleFactory):
    state = ArticleState.PUBLISHED
    published_at = factory.LazyFunction(timezone.now)
    channel = factory.LazyAttribute(lambda a: personal_channel(a.author))


class PublishedArticleFactory(ArticleFactory):
    """An already-published article. Slug is NOT generated by this factory —
    tests that exercise rendering paths should publish through
    `HANDLERS.articles.publish` to get the real slug-assignment behaviour;
    tests that just need a published row for fan-out / queries can use this.
    """

    state = ArticleState.PUBLISHED
    published_at = factory.LazyFunction(timezone.now)


class PendingArticleFactory(PublishedArticleFactory):
    """Published, but awaiting admin review — what an untrusted author's publish
    produces. Globally invisible, and visible to its author in edit mode.
    """

    global_visibility = ArticleGlobalVisibility.PENDING


def front_page_article(
    *,
    published_at: datetime | None = None,
    approved_at: datetime | None = None,
    project_status: str = ProjectStatus.APPROVED,
    **kwargs,
) -> Article:
    """A visible article on an approved project, eligible for the front page
    unless told otherwise. `approved_at` defaults to `published_at`, as it is
    for a trusted author."""
    published_at = published_at or timezone.now() - timedelta(days=1)
    return PublishedArticleFactory(
        project=ProjectFactory(status=project_status),
        published_at=published_at,
        approved_at=approved_at or published_at,
        **kwargs,
    )


class CompetitionFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Competition

    name = factory.Sequence(lambda n: f"Competition {n}")
    start_date = factory.LazyFunction(lambda: date(2025, 1, 1))
    submission_deadline = factory.LazyFunction(lambda: date(2025, 1, 31))
    voting_end_date = factory.LazyFunction(lambda: date(2025, 2, 15))
    winner = None

    @factory.post_generation
    def projects(self, create, extracted, **kwargs) -> None:
        if not create or not extracted:
            return
        # Through the entry model rather than projects.add(), so factory-built
        # competitions carry the same provenance a real one does instead of a
        # blank entered_via.
        CompetitionEntry.objects.bulk_create(
            CompetitionEntry(
                competition=self,
                project=project,
                entered_via=EntrySource.ADMIN,
            )
            for project in extracted
        )


class CompetitionEntryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = CompetitionEntry

    competition = factory.SubFactory(CompetitionFactory)
    project = factory.SubFactory(ProjectFactory)
    entered_via = EntrySource.MANUAL


class CompetitionReviewerFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = CompetitionReviewer

    user = factory.SubFactory(UserFactory)
    competition = factory.SubFactory(CompetitionFactory)


class ProjectRankingFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ProjectRanking

    reviewer = factory.SubFactory(UserFactory)
    competition = factory.SubFactory(CompetitionFactory)
    project = factory.SubFactory(ProjectFactory)
    position = factory.Sequence(lambda n: n + 1)


class ReviewerGroupFactory(factory.django.DjangoModelFactory):
    """A panel: explicit members only."""

    class Meta:
        model = ReviewerGroup
        skip_postgeneration_save = True

    name = factory.Sequence(lambda n: f"Panel {n}")
    includes_all_users = False

    @factory.post_generation
    def members(self, create, extracted, **kwargs) -> None:
        if create and extracted:
            self.members.add(*extracted)


def voting_competition(group: ReviewerGroup | None = None, **kwargs) -> Competition:
    """A competition open for review. Without a group it reviews as Everyone."""
    if group is not None:
        kwargs["reviewer_group"] = group
    return CompetitionFactory(status=CompetitionStatus.VOTING, **kwargs)


def review_of(
    user,
    competition: Competition,
    status: str = ReviewStatus.IN_PROGRESS,
    ranked: list[Project] | None = None,
) -> CompetitionReviewer:
    """A review the user has started, with `ranked` saved in that order."""
    review = CompetitionReviewerFactory(
        user=user, competition=competition, status=status
    )
    for position, project in enumerate(ranked or [], start=1):
        ProjectRankingFactory(
            reviewer=user, competition=competition, project=project, position=position
        )
    return review


class BroadcastEmailFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = BroadcastEmail

    subject = factory.Sequence(lambda n: f"Broadcast {n}")
    body_markdown = "Hello **world**!\n\nThis is a test broadcast."
    email_type = None
    created_by = factory.SubFactory(UserFactory, is_staff=True, is_superuser=True)

    @factory.post_generation
    def individual_recipients(self, create, extracted, **kwargs) -> None:
        if not create or not extracted:
            return
        self.individual_recipients.add(*extracted)


class BroadcastEmailImageFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = BroadcastEmailImage

    broadcast_email = factory.SubFactory(BroadcastEmailFactory)
    image = factory.django.ImageField(filename="test-image.png")
    original_filename = factory.Sequence(lambda n: f"image_{n}.png")


class EmailVerificationCodeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = EmailVerificationCode

    user = factory.SubFactory(UserFactory)
    code = factory.Sequence(lambda n: f"{n:06d}")
    expires_at = factory.LazyFunction(lambda: timezone.now() + timedelta(minutes=15))


class PasswordResetCodeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PasswordResetCode

    user = factory.SubFactory(UserFactory)
    code = factory.Sequence(lambda n: f"{n:06d}")
    attempts = 0
    expires_at = factory.LazyFunction(lambda: timezone.now() + timedelta(minutes=15))
