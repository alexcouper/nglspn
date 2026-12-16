import type {
  Discussion,
  ModerationRow,
  ModerationUser,
  ReviewCompetitionDetailResponse,
  Reply,
  ReviewProject,
  User,
} from "@/lib/api";

let tokenCounter = 0;

export function makeAccessToken(): string {
  tokenCounter += 1;
  return `access-token-${tokenCounter}`;
}

/** Signed in, as far as the browser can tell: an access token in localStorage. */
export function seedAccessToken(token: string = makeAccessToken()): string {
  localStorage.setItem("access_token", token);
  return token;
}

/**
 * An access token shaped like the backend's: a JWT whose payload names the
 * user. The signature is nonsense; the client never checks it.
 */
export function makeAccessTokenFor(userId: string): string {
  const encode = (value: unknown) =>
    btoa(JSON.stringify(value)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode({ user_id: userId, type: "access" })}.signature`;
}

/** A refresh token left behind by a build that kept it in localStorage. */
export function seedLegacyRefreshToken(): string {
  tokenCounter += 1;
  const token = `legacy-refresh-token-${tokenCounter}`;
  localStorage.setItem("refresh_token", token);
  return token;
}

let userCounter = 0;

export function makeUser(overrides: Partial<User> = {}): User {
  userCounter += 1;
  return {
    id: `user-${userCounter}`,
    email: `user${userCounter}@example.com`,
    first_name: "Test",
    last_name: `User ${userCounter}`,
    info: "",
    is_verified: true,
    is_system_user: false,
    avatar_url: null,
    created_at: "2026-01-01T00:00:00Z",
    groups: [],
    is_moderator: false,
    opt_in_to_external_promotions: true,
    discussion_email_frequency: "hourly",
    article_email_frequency: "hourly",
    pending_onboarding_steps: [],
    ...overrides,
  };
}

let reviewProjectCounter = 0;

export function makeReviewProject(
  overrides: Partial<ReviewProject> = {},
): ReviewProject {
  reviewProjectCounter += 1;
  return {
    id: `project-${reviewProjectCounter}`,
    slug: `project-${reviewProjectCounter}`,
    title: `Project ${reviewProjectCounter}`,
    tagline: "",
    description: "",
    website_url: "https://example.com",
    my_ranking: null,
    ...overrides,
  };
}

export function makeReviewProjects(count: number): ReviewProject[] {
  return Array.from({ length: count }, () => makeReviewProject());
}

export function makeReviewCompetitionDetail(
  overrides: Partial<ReviewCompetitionDetailResponse> = {},
): ReviewCompetitionDetailResponse {
  return {
    id: "competition-1",
    name: "Test Competition",
    start_date: "2025-01-01",
    submission_deadline: "2025-01-31",
    my_review_status: "in_progress",
    ranked_projects: [],
    pool_projects: [],
    ...overrides,
  };
}

/** A ready review state with the given ballot split, as the server returns it. */
export function makeReadyReviewState(
  ranked: ReviewProject[],
  pool: ReviewProject[],
  overrides: Partial<ReviewCompetitionDetailResponse> = {},
) {
  const data = makeReviewCompetitionDetail({
    ranked_projects: ranked.map((project, index) => ({
      ...project,
      my_ranking: index + 1,
    })),
    pool_projects: pool,
    ...overrides,
  });
  return {
    kind: "ready" as const,
    data,
    ranked: data.ranked_projects,
    pool: data.pool_projects,
  };
}

let moderationRowCounter = 0;

/** A queue row: an assumed author's live article with an open item. */
export function makeModerationRow(
  overrides: Partial<ModerationRow> = {},
): ModerationRow {
  moderationRowCounter += 1;
  const n = moderationRowCounter;
  return {
    type: "article",
    id: `article-${n}`,
    title: `Article ${n}`,
    excerpt: `What article ${n} says`,
    body: null,
    link: `/projects/a-project/articles/article-${n}`,
    state: "auto",
    is_live: true,
    published_at: "2026-12-01T10:00:00Z",
    content_edited_at: "2026-12-01T10:00:00Z",
    author: {
      id: `author-${n}`,
      name: `Author ${n}`,
      trust_level: "assumed",
      joined_at: "2026-11-01T10:00:00Z",
    },
    last_decision: null,
    item: {
      id: `item-${n}`,
      reason: "new_content",
      status: "open",
      created_at: "2026-12-01T10:00:00Z",
    },
    ...overrides,
  };
}

let moderationUserCounter = 0;

export function makeModerationUser(
  overrides: Partial<ModerationUser> = {},
): ModerationUser {
  moderationUserCounter += 1;
  return {
    id: `user-m${moderationUserCounter}`,
    name: `Person ${moderationUserCounter}`,
    trust_level: "assumed",
    joined_at: "2026-11-01T10:00:00Z",
    is_moderator: false,
    open_item_count: 0,
    ...overrides,
  };
}

let discussionCounter = 0;

export function makeReply(overrides: Partial<Reply> = {}): Reply {
  discussionCounter += 1;
  return {
    id: `reply-${discussionCounter}`,
    body: `Reply ${discussionCounter}`,
    created_at: "2026-12-01T10:00:00Z",
    author: { id: `author-${discussionCounter}`, first_name: "Reply", last_name: "Author" },
    is_edited: false,
    moderation_state: "visible",
    ...overrides,
  };
}

export function makeDiscussion(overrides: Partial<Discussion> = {}): Discussion {
  discussionCounter += 1;
  return {
    id: `discussion-${discussionCounter}`,
    body: `Discussion ${discussionCounter}`,
    created_at: "2026-12-01T10:00:00Z",
    author: { id: `author-${discussionCounter}`, first_name: "Thread", last_name: "Author" },
    is_edited: false,
    moderation_state: "visible",
    replies: [],
    ...overrides,
  };
}
