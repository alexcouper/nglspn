import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type {
  ModerationHistoryEntry,
  ModerationQueuePage,
  ModerationRow,
} from "@/lib/api";
import { ToastsProvider } from "@/contexts/toasts";
import { ToastContainer } from "@/components/ToastContainer";
import { makeModerationRow } from "@/test/factories";

// The URL, as the page sees it. `router.replace` moves it and re-renders, as
// a navigation would.
const location = { query: "" };
const replace = vi.fn((url: string) => {
  location.query = url.split("?")[1] ?? "";
  rerender();
});

vi.mock("@/hooks/useRequireModerator", () => ({
  useRequireModerator: () => ({ isReady: true, isLoading: false }),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/moderation/content",
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(location.query),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    moderation: {
      listContent: vi.fn(),
      history: vi.fn(),
      accept: vi.fn(),
      reject: vi.fn(),
      setTrustLevel: vi.fn(),
    },
  },
}));

const { api } = await import("@/lib/api");
const { ModerationContent } = await import("./ModerationContent");

const listContent = vi.mocked(api.moderation.listContent);
const historyCall = vi.mocked(api.moderation.history);
const acceptCall = vi.mocked(api.moderation.accept);

// ------------------------------------------------------------------ factories

function pageOf(...rows: ModerationRow[]): ModerationQueuePage {
  return { rows, total: rows.length, page: 1, per_page: 20, pages: 1 };
}

const MOD_DECISION = {
  note: "",
  resolved_by_id: "mod-1",
  resolved_by_name: "Mod",
  resolved_at: "2026-12-10T10:00:00Z",
};

function reviewedRow(
  status: "accepted" | "rejected",
  overrides: Partial<ModerationRow> = {},
): ModerationRow {
  return makeModerationRow({
    is_live: status === "accepted",
    item: null,
    last_decision: { ...MOD_DECISION, status },
    content_edited_at: "2026-12-01T10:00:00Z",
    ...overrides,
  });
}

function historyEntry(
  overrides: Partial<ModerationHistoryEntry> = {},
): ModerationHistoryEntry {
  return {
    id: "item-h",
    reason: "moderator_action",
    status: "rejected",
    note: "Looked like spam",
    resolved_by_id: "mod-1",
    resolved_by_name: "Mod",
    resolved_at: "2026-12-10T10:00:00Z",
    created_at: "2026-12-10T10:00:00Z",
    ...overrides,
  };
}

// ------------------------------------------------------------------- mounting

let mounted: { root: Root; container: HTMLElement } | null = null;

function tree() {
  return (
    <ToastsProvider>
      <ModerationContent />
      <ToastContainer />
    </ToastsProvider>
  );
}

function rerender() {
  mounted?.root.render(tree());
}

async function mountContent(query = "") {
  location.query = query;
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  mounted = { root, container };
  await act(async () => {
    root.render(tree());
  });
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
  listContent.mockResolvedValue(pageOf());
});

// -------------------------------------------------------------------- actions

function buttonNamed(scope: ParentNode, name: string): HTMLButtonElement {
  const button = Array.from(scope.querySelectorAll("button")).find(
    (b) => b.textContent?.trim() === name,
  );
  if (!button) throw new Error(`no button named ${name}`);
  return button;
}

function rowTitled(container: HTMLElement, title: string): HTMLElement {
  const row = container.querySelector<HTMLElement>(`article[aria-label="${title}"]`);
  if (!row) throw new Error(`no row titled ${title}`);
  return row;
}

function field<T extends HTMLElement>(container: HTMLElement, name: string): T {
  return container.querySelector<T>(`[name="${name}"]`)!;
}

async function click(element: HTMLElement) {
  await act(async () => {
    element.click();
  });
}

async function choose(select: HTMLSelectElement, value: string) {
  await act(async () => {
    select.value = value;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

async function typeInto(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )!.set!;
  await act(async () => {
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

// --------------------------------------------------------------- expectations

function expectLastRequest(filters: object) {
  expect(listContent).toHaveBeenLastCalledWith({
    type: undefined,
    state: undefined,
    author: undefined,
    q: undefined,
    page: undefined,
    ...filters,
  });
}

function expectUrl(query: string) {
  expect(replace).toHaveBeenLastCalledWith(
    query ? `/moderation/content?${query}` : "/moderation/content",
  );
}

function rowTitles(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("article")).map(
    (a) => a.getAttribute("aria-label") ?? "",
  );
}

// ------------------------------------------------------------------ the tests

describe("ModerationContent filters", () => {
  it("asks for everything when the URL names no filter", async () => {
    listContent.mockResolvedValue(pageOf(makeModerationRow({ title: "Post" })));

    const container = await mountContent();

    expectLastRequest({});
    expect(rowTitles(container)).toEqual(["Post"]);
  });

  it("reads its filters from the URL", async () => {
    const container = await mountContent("type=article&state=edited&q=otters");

    expectLastRequest({ type: "article", state: "edited", q: "otters" });
    expect(field<HTMLSelectElement>(container, "type").value).toBe("article");
    expect(field<HTMLSelectElement>(container, "state").value).toBe("edited");
    expect(field<HTMLInputElement>(container, "q").value).toBe("otters");
  });

  it("ignores a filter value it does not know", async () => {
    await mountContent("type=avatar&state=gone");

    expectLastRequest({});
  });

  it("puts a chosen state in the URL and asks for it", async () => {
    const container = await mountContent("type=project");

    await choose(field(container, "state"), "hidden");

    expectUrl("type=project&state=hidden");
    expectLastRequest({ type: "project", state: "hidden" });
  });

  it("searches by author and text when the form is submitted", async () => {
    const container = await mountContent();

    await typeInto(field(container, "author"), " spam bot ");
    await typeInto(field(container, "q"), "otters");
    await click(buttonNamed(container, "Search"));

    expectUrl("author=spam+bot&q=otters");
    expectLastRequest({ author: "spam bot", q: "otters" });
  });

  it("starts again at page 1 when a filter changes", async () => {
    const container = await mountContent("state=live&page=3");
    expectLastRequest({ state: "live", page: 3 });

    await choose(field(container, "type"), "discussion");

    expectUrl("type=discussion&state=live");
  });

  it("clears every filter at once", async () => {
    const container = await mountContent("state=live&q=otters");

    await click(buttonNamed(container, "Clear filters"));

    expectUrl("");
    expectLastRequest({});
  });

  it("says so when nothing matches", async () => {
    const container = await mountContent("q=nothing");

    expect(container.textContent).toContain("Nothing matches these filters.");
  });
});

describe("ModerationContent rows", () => {
  it("shows the last decision, or that there was none", async () => {
    listContent.mockResolvedValue(
      pageOf(
        reviewedRow("rejected", { title: "Decided" }),
        makeModerationRow({ title: "Untouched", item: null }),
      ),
    );

    const container = await mountContent();

    expect(rowTitled(container, "Decided").textContent).toContain(
      "Rejected by Mod",
    );
    expect(rowTitled(container, "Untouched").textContent).toContain(
      "Never reviewed",
    );
  });

  it("unfolds a row's decision history", async () => {
    listContent.mockResolvedValue(
      pageOf(reviewedRow("rejected", { title: "Decided", id: "a-9" })),
    );
    historyCall.mockResolvedValue([
      historyEntry({ id: "h-2", status: "rejected", note: "Looked like spam" }),
      historyEntry({ id: "h-1", status: "accepted", note: "" }),
    ]);
    const container = await mountContent();

    await click(buttonNamed(rowTitled(container, "Decided"), "History"));

    expect(historyCall).toHaveBeenCalledWith("article", "a-9");
    const entries = Array.from(
      container.querySelectorAll('ol[aria-label="Decision history"] li'),
    ).map((li) => li.textContent);
    expect(entries).toHaveLength(2);
    expect(entries[0]).toContain("Looked like spam");
    expect(entries[1]).toContain("Accepted by Mod");
  });

  it("marks a row edited after its last decision", async () => {
    listContent.mockResolvedValue(
      pageOf(
        reviewedRow("accepted", {
          title: "Changed",
          content_edited_at: "2026-12-12T10:00:00Z",
        }),
        reviewedRow("accepted", { title: "Unchanged" }),
      ),
    );

    const container = await mountContent();

    expect(rowTitled(container, "Changed").textContent).toContain(
      "Edited since review",
    );
    expect(rowTitled(container, "Unchanged").textContent).not.toContain(
      "Edited since review",
    );
  });

  it("offers no decision that would change nothing", async () => {
    listContent.mockResolvedValue(
      pageOf(
        reviewedRow("accepted", { title: "Accepted" }),
        reviewedRow("rejected", { title: "Rejected" }),
      ),
    );

    const container = await mountContent();

    const accepted = rowTitled(container, "Accepted");
    const rejected = rowTitled(container, "Rejected");
    expect(buttonNamed(accepted, "Accept").disabled).toBe(true);
    expect(buttonNamed(accepted, "Reject").disabled).toBe(false);
    expect(buttonNamed(rejected, "Reject").disabled).toBe(true);
    expect(buttonNamed(rejected, "Accept").disabled).toBe(false);
  });

  it("still offers Accept on an accepted row edited since", async () => {
    listContent.mockResolvedValue(
      pageOf(
        reviewedRow("accepted", {
          title: "Changed",
          content_edited_at: "2026-12-12T10:00:00Z",
        }),
      ),
    );

    const container = await mountContent();

    expect(buttonNamed(rowTitled(container, "Changed"), "Accept").disabled).toBe(
      false,
    );
  });

  it("keeps a decided row in place, showing its new state", async () => {
    const row = reviewedRow("rejected", { title: "Back again" });
    listContent.mockResolvedValue(pageOf(row));
    acceptCall.mockResolvedValue({
      ...row,
      is_live: true,
      last_decision: { ...MOD_DECISION, status: "accepted" },
    });
    const container = await mountContent("state=hidden");

    await click(buttonNamed(rowTitled(container, "Back again"), "Accept"));

    expect(rowTitles(container)).toEqual(["Back again"]);
    expect(rowTitled(container, "Back again").textContent).toContain("Live");
  });

  it("links a hidden article to the moderator preview", async () => {
    listContent.mockResolvedValue(
      pageOf(
        reviewedRow("rejected", { title: "Hidden", id: "a-1" }),
        reviewedRow("accepted", { title: "Live", link: "/users/u-1/articles/live" }),
      ),
    );

    const container = await mountContent();

    const links = (title: string) =>
      rowTitled(container, title).querySelector("a")!.getAttribute("href");
    expect(links("Hidden")).toBe("/moderation/preview/article/a-1");
    expect(links("Live")).toBe("/users/u-1/articles/live");
  });

  it("links a live discussion to its thread and a hidden one nowhere", async () => {
    listContent.mockResolvedValue(
      pageOf(
        makeModerationRow({
          type: "discussion",
          title: "Live talk",
          link: "/projects/p?comment=d-1#discussions",
          is_live: true,
        }),
        makeModerationRow({
          type: "discussion",
          title: "Rejected talk",
          body: "Rejected talk, in full",
          state: "rejected",
          is_live: false,
        }),
      ),
    );

    const container = await mountContent();

    expect(
      rowTitled(container, "Live talk").querySelector("a")!.getAttribute("href"),
    ).toBe("/projects/p?comment=d-1#discussions");
    const hidden = rowTitled(container, "Rejected talk");
    expect(hidden.querySelector("a")).toBeNull();
    expect(hidden.textContent).toContain("Rejected talk, in full");
  });

  it("shows a discussion's whole text on request", async () => {
    const whole = `${"word ".repeat(80)}and the last word`;
    listContent.mockResolvedValue(
      pageOf(
        makeModerationRow({
          type: "discussion",
          title: "A long discussion",
          excerpt: "word word word…",
          body: whole,
        }),
      ),
    );
    const container = await mountContent();
    const row = rowTitled(container, "A long discussion");
    expect(row.textContent).not.toContain("and the last word");

    await click(buttonNamed(row, "Show full text"));

    expect(row.textContent).toContain("and the last word");
  });
});
