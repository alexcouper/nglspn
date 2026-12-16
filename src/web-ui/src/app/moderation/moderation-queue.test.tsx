import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { ModerationQueuePage, ModerationRow } from "@/lib/api";
import { ToastsProvider } from "@/contexts/toasts";
import { ToastContainer } from "@/components/ToastContainer";
import { makeModerationRow, makeModerationUser } from "@/test/factories";

vi.mock("@/hooks/useRequireModerator", () => ({
  useRequireModerator: () => ({ isReady: true, isLoading: false }),
}));

vi.mock("next/navigation", () => ({ usePathname: () => "/moderation" }));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    moderation: {
      listQueue: vi.fn(),
      accept: vi.fn(),
      reject: vi.fn(),
      setTrustLevel: vi.fn(),
    },
  },
}));

const { api } = await import("@/lib/api");
const { ModerationQueue } = await import("./ModerationQueue");

const listQueue = api.moderation.listQueue as ReturnType<typeof vi.fn>;
const acceptCall = api.moderation.accept as ReturnType<typeof vi.fn>;
const rejectCall = api.moderation.reject as ReturnType<typeof vi.fn>;
const setTrustCall = api.moderation.setTrustLevel as ReturnType<typeof vi.fn>;

// ------------------------------------------------------------------ factories

function pageOf(...rows: ModerationRow[]): ModerationQueuePage {
  return { rows, total: rows.length, page: 1, per_page: 20, pages: 1 };
}

function heldDiscussion(overrides: Partial<ModerationRow> = {}): ModerationRow {
  const body = `${"word ".repeat(80)}and the last word`;
  return makeModerationRow({
    type: "discussion",
    id: "d-1",
    title: "word word word…",
    excerpt: "word word word…",
    body,
    link: "/projects/p/?comment=d-1#discussions",
    state: "pending",
    is_live: false,
    item: {
      id: "item-d",
      reason: "distrusted_author",
      status: "open",
      created_at: "2026-12-01T10:00:00Z",
    },
    ...overrides,
  });
}

function accepted(row: ModerationRow): ModerationRow {
  return {
    ...row,
    is_live: true,
    item: { ...row.item!, status: "accepted" },
    last_decision: {
      status: "accepted",
      note: "",
      resolved_by_id: "mod-1",
      resolved_by_name: "Mod",
      resolved_at: "2026-12-16T10:00:00Z",
    },
  };
}

function rejectedWithDistrust(row: ModerationRow): ModerationRow {
  return {
    ...row,
    is_live: false,
    author: { ...row.author!, trust_level: "distrusted" },
    item: { ...row.item!, status: "rejected" },
  };
}

// ------------------------------------------------------------------- mounting

let mounted: { root: Root; container: HTMLElement } | null = null;

async function mountQueue() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <ToastsProvider>
        <ModerationQueue />
        <ToastContainer />
      </ToastsProvider>,
    );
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

async function click(element: HTMLElement) {
  await act(async () => {
    element.click();
  });
}

async function typeInto(field: HTMLTextAreaElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLTextAreaElement.prototype,
    "value",
  )!.set!;
  await act(async () => {
    setter.call(field, value);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function choose(select: HTMLSelectElement, value: string) {
  await act(async () => {
    select.value = value;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

async function rejectWithDistrust(container: HTMLElement, title: string, note: string) {
  await click(buttonNamed(rowTitled(container, title), "Reject"));
  const dialog = container.querySelector("dialog")!;
  await typeInto(dialog.querySelector("textarea")!, note);
  await click(dialog.querySelector<HTMLInputElement>('input[type="checkbox"]')!);
  await click(buttonNamed(dialog, "Reject"));
}

// --------------------------------------------------------------- expectations

function rowTitles(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("article")).map(
    (a) => a.getAttribute("aria-label") ?? "",
  );
}

function expectToast(text: string) {
  expect(document.body.textContent).toContain(text);
}

// ------------------------------------------------------------------ the tests

beforeEach(() => {
  vi.clearAllMocks();
});

describe("ModerationQueue", () => {
  it("opens on the Flagged tab", async () => {
    listQueue.mockResolvedValue(pageOf(makeModerationRow({ title: "Spam post" })));

    const container = await mountQueue();

    expect(listQueue).toHaveBeenCalledWith("flagged", 1);
    expect(rowTitles(container)).toEqual(["Spam post"]);
  });

  it("drops an accepted row from the open tab and says so", async () => {
    const row = makeModerationRow({ title: "Fine post" });
    const other = makeModerationRow({ title: "Other post" });
    listQueue.mockResolvedValue(pageOf(row, other));
    acceptCall.mockResolvedValue(accepted(row));
    const container = await mountQueue();

    await click(buttonNamed(rowTitled(container, "Fine post"), "Accept"));

    expect(acceptCall).toHaveBeenCalledWith("article", row.id);
    expect(rowTitles(container)).toEqual(["Other post"]);
    expectToast("Accepted “Fine post”");
  });

  it("shows a held discussion's whole text and no link to its thread", async () => {
    listQueue.mockResolvedValue(pageOf(heldDiscussion({ title: "Held talk" })));

    const container = await mountQueue();

    const row = rowTitled(container, "Held talk");
    expect(row.textContent).toContain("and the last word");
    expect(row.querySelector("a")).toBeNull();
  });

  it("accepts a held discussion", async () => {
    const row = heldDiscussion({ title: "Held talk" });
    listQueue.mockResolvedValue(pageOf(row));
    acceptCall.mockResolvedValue(accepted({ ...row, state: "visible" }));
    const container = await mountQueue();

    await click(buttonNamed(rowTitled(container, "Held talk"), "Accept"));

    expect(acceptCall).toHaveBeenCalledWith("discussion", "d-1");
    expect(rowTitles(container)).toEqual([]);
    expectToast("Accepted “Held talk”");
  });

  it("rejects a discussion", async () => {
    const row = heldDiscussion({ title: "Spam talk" });
    listQueue.mockResolvedValue(pageOf(row));
    rejectCall.mockResolvedValue(rejectedWithDistrust(row));
    const container = await mountQueue();

    await rejectWithDistrust(container, "Spam talk", "Spam");

    expect(rejectCall).toHaveBeenCalledWith("discussion", "d-1", {
      note: "Spam",
      distrust_author: true,
    });
  });

  it("rejects with a note and distrusts the author in one go", async () => {
    const row = makeModerationRow({ title: "Bot post" });
    listQueue.mockResolvedValue(pageOf(row));
    rejectCall.mockResolvedValue(rejectedWithDistrust(row));
    const container = await mountQueue();

    await rejectWithDistrust(container, "Bot post", "Posted by a bot");

    expect(rejectCall).toHaveBeenCalledWith("article", row.id, {
      note: "Posted by a bot",
      distrust_author: true,
    });
    expect(rowTitles(container)).toEqual([]);
    expectToast("Rejected “Bot post”, and its author is now distrusted");
  });

  it("keeps the row and shows an error when a decision fails", async () => {
    listQueue.mockResolvedValue(pageOf(makeModerationRow({ title: "Stuck" })));
    acceptCall.mockRejectedValue(new Error("boom"));
    const container = await mountQueue();

    await click(buttonNamed(rowTitled(container, "Stuck"), "Accept"));

    expect(rowTitles(container)).toEqual(["Stuck"]);
    expectToast("Could not save the decision");
  });

  it("loads another tab when it is chosen", async () => {
    listQueue
      .mockResolvedValueOnce(pageOf(makeModerationRow({ title: "Waiting" })))
      .mockResolvedValueOnce(pageOf(makeModerationRow({ title: "Decided" })));
    const container = await mountQueue();

    await click(buttonNamed(container, "Resolved"));

    expect(listQueue).toHaveBeenLastCalledWith("resolved", 1);
    expect(rowTitles(container)).toEqual(["Decided"]);
  });

  it("keeps a decided row in Resolved, showing the new decision", async () => {
    const row = makeModerationRow({ title: "Second look" });
    listQueue.mockResolvedValue(pageOf(row));
    acceptCall.mockResolvedValue(accepted(row));
    const container = await mountQueue();
    await click(buttonNamed(container, "Resolved"));

    await click(buttonNamed(rowTitled(container, "Second look"), "Accept"));

    expect(rowTitled(container, "Second look").textContent).toContain(
      "Accepted by Mod",
    );
  });

  it("says so when a tab is empty", async () => {
    listQueue.mockResolvedValue(pageOf());

    const container = await mountQueue();

    expect(container.textContent).toContain("Nothing flagged.");
  });

  it("shows an error when the queue cannot load", async () => {
    listQueue.mockRejectedValue(new Error("down"));

    await mountQueue();

    expectToast("Could not load the queue");
  });

  it("changes the author's trust level from the row", async () => {
    const row = makeModerationRow({ title: "Post" });
    listQueue.mockResolvedValue(pageOf(row));
    setTrustCall.mockResolvedValue(
      makeModerationUser({ id: row.author!.id, trust_level: "trusted" }),
    );
    const container = await mountQueue();

    await click(buttonNamed(container, row.author!.name));
    await choose(container.querySelector("select")!, "trusted");

    expect(setTrustCall).toHaveBeenCalledWith(row.author!.id, "trusted");
    expect(container.querySelector("select")!.value).toBe("trusted");
    expectToast(`${row.author!.name} is now Trusted`);
  });
});
