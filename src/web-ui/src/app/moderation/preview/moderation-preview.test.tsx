import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { Article, Project } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/base";

vi.mock("@/hooks/useRequireModerator", () => ({
  useRequireModerator: () => ({ isReady: true, isLoading: false }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/moderation/preview",
}));
vi.mock("@/contexts/auth", () => ({
  useAuth: () => ({ isAuthenticated: true, isLoading: false }),
}));
vi.mock("@/contexts/notifications", () => ({
  useNotifications: () => ({ markArticleRead: vi.fn().mockResolvedValue(undefined) }),
}));
// The project page has its own tests; here it only has to receive the project.
vi.mock("@/app/projects/[slug]/ProjectDetailContent", () => ({
  ProjectDetailContent: ({ project }: { project: Project }) => (
    <div data-testid="project-detail">{project.description}</div>
  ),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    moderation: { getArticle: vi.fn() },
    projects: { get: vi.fn() },
  },
}));

const { api } = await import("@/lib/api");
const { ModerationPreview } = await import("./ModerationPreview");

const getArticle = vi.mocked(api.moderation.getArticle);
const getProject = vi.mocked(api.projects.get);

// ------------------------------------------------------------------ factories

function project(overrides: Partial<Project> = {}): Project {
  return {
    id: "p-1",
    slug: "a-project",
    title: "A Project",
    description: "What the project does, in full",
    status: "pending",
    images: [],
    ...overrides,
  } as Project;
}

function hiddenArticle(overrides: Partial<Article> = {}): Article {
  return {
    id: "a-1",
    title: "Held for review",
    body: "Every word of the body, down to the last paragraph.",
    summary: "",
    summary_display: "",
    slug: "held-for-review",
    state: "published",
    global_visibility: "pending",
    is_globally_visible: false,
    published_at: "2026-12-01T09:00:00Z",
    project: { id: "p-1", slug: "a-project", title: "A Project" },
    channel: { id: "ch-1", name: "Updates" },
    author: { id: "u-1", first_name: "Spam", last_name: "Bot", is_system_user: false },
    listing_image_url: null,
    listing_crop: null,
    ...overrides,
  } as Article;
}

function notFound(): ApiRequestError {
  return new ApiRequestError("Not found", { detail: "Not found" }, 404);
}

// ------------------------------------------------------------------- mounting

let mounted: { root: Root; container: HTMLElement } | null = null;

async function mountPreview(type: string, id: string) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(<ModerationPreview type={type} id={id} />);
  });
  mounted = { root, container };
  return container;
}

afterEach(() => {
  if (mounted) {
    const { root, container } = mounted;
    act(() => root.unmount());
    container.remove();
    mounted = null;
  }
});

beforeEach(() => {
  vi.clearAllMocks();
});

// ------------------------------------------------------------------ the tests

describe("ModerationPreview", () => {
  it("shows a hidden project article in full, under its project", async () => {
    getArticle.mockResolvedValue(hiddenArticle());
    getProject.mockResolvedValue(project());

    const container = await mountPreview("article", "a-1");

    expect(getArticle).toHaveBeenCalledWith("a-1");
    expect(getProject).toHaveBeenCalledWith("p-1");
    expect(container.textContent).toContain("Held for review");
    expect(container.textContent).toContain(
      "Every word of the body, down to the last paragraph.",
    );
    expect(container.textContent).toContain("hidden from the public");
  });

  it("shows an author-owned article without asking for a project", async () => {
    getArticle.mockResolvedValue(hiddenArticle({ project: null }));

    const container = await mountPreview("article", "a-1");

    expect(getProject).not.toHaveBeenCalled();
    expect(container.textContent).toContain("Every word of the body");
  });

  it("shows a submitted project", async () => {
    getProject.mockResolvedValue(project());

    const container = await mountPreview("project", "p-1");

    expect(getProject).toHaveBeenCalledWith("p-1");
    expect(
      container.querySelector('[data-testid="project-detail"]')?.textContent,
    ).toBe("What the project does, in full");
  });

  it("says so when there is nothing to preview", async () => {
    getArticle.mockRejectedValue(notFound());

    const container = await mountPreview("article", "draft-id");

    expect(container.textContent).toContain("Nothing to preview here");
  });

  it("does not try to preview a discussion", async () => {
    const container = await mountPreview("discussion", "d-1");

    expect(getArticle).not.toHaveBeenCalled();
    expect(getProject).not.toHaveBeenCalled();
    expect(container.textContent).toContain("Nothing to preview here");
  });

  it("links back to the content view", async () => {
    getProject.mockResolvedValue(project());

    const container = await mountPreview("project", "p-1");

    expect(
      container.querySelector('a[href="/moderation/content"]')?.textContent,
    ).toBe("Back to content");
  });
});
