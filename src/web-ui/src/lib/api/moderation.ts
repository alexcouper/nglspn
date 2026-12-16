import type { components } from "../api-types";
import type { Article } from "./articles";
import type { APIClient } from "./base";

export type ModerationRow = components["schemas"]["ModerationRowResponse"];
export type ModerationQueuePage = components["schemas"]["ModerationQueueResponse"];
export type ModerationHistoryEntry =
  components["schemas"]["ModerationHistoryEntry"];
export type ModerationUser = components["schemas"]["ModerationUserResponse"];
export type ModerationUserPage =
  components["schemas"]["ModerationUserListResponse"];
export type ModerationSubjectType = ModerationRow["type"];
export type TrustLevel = ModerationUser["trust_level"];
export type ModerationQueue = "flagged" | "recent" | "resolved";
export type ContentState = "live" | "hidden" | "edited";

export const SUBJECT_TYPES: readonly ModerationSubjectType[] = [
  "article",
  "project",
  "discussion",
];
export const CONTENT_STATES: readonly ContentState[] = ["live", "hidden", "edited"];

// The content view's filters; a missing one means "any".
export interface ContentFilters {
  type?: ModerationSubjectType;
  state?: ContentState;
  author?: string;
  q?: string;
  page?: number;
}

export const TRUST_LEVELS: readonly TrustLevel[] = [
  "distrusted",
  "assumed",
  "trusted",
];

export interface RejectInput {
  note: string;
  distrust_author: boolean;
}

// Every route 404s for anyone who is not a moderator.
export class ModerationClient {
  constructor(private client: APIClient) {}

  async listQueue(
    queue: ModerationQueue,
    page = 1,
  ): Promise<ModerationQueuePage> {
    const params = new URLSearchParams({ queue, page: String(page) });
    return this.client.request<ModerationQueuePage>(
      `/api/moderation/items?${params}`,
    );
  }

  async listContent(filters: ContentFilters): Promise<ModerationQueuePage> {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value !== undefined && value !== "") params.set(key, String(value));
    }
    return this.client.request<ModerationQueuePage>(
      `/api/moderation/content?${params}`,
    );
  }

  // A published article in full, hidden or not.
  async getArticle(id: string): Promise<Article> {
    return this.client.request<Article>(`/api/moderation/article/${id}`);
  }

  async accept(type: ModerationSubjectType, id: string): Promise<ModerationRow> {
    return this.client.request<ModerationRow>(
      `/api/moderation/${type}/${id}/accept`,
      { method: "POST" },
    );
  }

  async reject(
    type: ModerationSubjectType,
    id: string,
    input: RejectInput,
  ): Promise<ModerationRow> {
    return this.client.request<ModerationRow>(
      `/api/moderation/${type}/${id}/reject`,
      { method: "POST", body: JSON.stringify(input) },
    );
  }

  async history(
    type: ModerationSubjectType,
    id: string,
  ): Promise<ModerationHistoryEntry[]> {
    return this.client.request<ModerationHistoryEntry[]>(
      `/api/moderation/${type}/${id}/history`,
    );
  }

  async searchUsers(q: string, page = 1): Promise<ModerationUserPage> {
    const params = new URLSearchParams({ q, page: String(page) });
    return this.client.request<ModerationUserPage>(
      `/api/moderation/users?${params}`,
    );
  }

  async setTrustLevel(
    userId: string,
    trustLevel: TrustLevel,
  ): Promise<ModerationUser> {
    return this.client.request<ModerationUser>(
      `/api/moderation/users/${userId}/trust`,
      { method: "PUT", body: JSON.stringify({ trust_level: trustLevel }) },
    );
  }
}
