import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { ModerationUser } from "@/lib/api";
import { ToastsProvider } from "@/contexts/toasts";
import { ToastContainer } from "@/components/ToastContainer";
import { makeModerationUser } from "@/test/factories";

vi.mock("@/hooks/useRequireModerator", () => ({
  useRequireModerator: () => ({ isReady: true, isLoading: false }),
}));

vi.mock("next/navigation", () => ({ usePathname: () => "/moderation/users" }));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { moderation: { searchUsers: vi.fn(), setTrustLevel: vi.fn() } },
}));

const { api } = await import("@/lib/api");
const { ModerationUsers } = await import("./ModerationUsers");

const searchUsers = api.moderation.searchUsers as ReturnType<typeof vi.fn>;
const setTrustLevel = api.moderation.setTrustLevel as ReturnType<typeof vi.fn>;

const SEARCH_DELAY_MS = 250;

function found(...rows: ModerationUser[]) {
  return { rows, total: rows.length, page: 1, per_page: 20, pages: 1 };
}

function pageOf(pages: number, page: number, ...rows: ModerationUser[]) {
  return { rows, total: pages * 20, page, per_page: 20, pages };
}

let mounted: { root: Root; container: HTMLElement } | null = null;

async function mountUsers() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <ToastsProvider>
        <ModerationUsers />
        <ToastContainer />
      </ToastsProvider>,
    );
  });
  mounted = { root, container };
  await settleSearch();
  return container;
}

async function settleSearch() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(SEARCH_DELAY_MS);
  });
}

async function search(container: HTMLElement, text: string) {
  const input = container.querySelector<HTMLInputElement>('input[type="search"]')!;
  const setter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )!.set!;
  await act(async () => {
    setter.call(input, text);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await settleSearch();
}

async function chooseTrust(container: HTMLElement, name: string, level: string) {
  const select = container.querySelector<HTMLSelectElement>(
    `select[aria-label="Trust level for ${name}"]`,
  )!;
  await act(async () => {
    select.value = level;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

async function clickButton(container: HTMLElement, label: string) {
  const button = Array.from(container.querySelectorAll("button")).find(
    (b) => b.textContent === label,
  )!;
  await act(async () => {
    button.click();
  });
  await settleSearch();
}

function button(container: HTMLElement, label: string) {
  return Array.from(container.querySelectorAll("button")).find(
    (b) => b.textContent === label,
  );
}

function listedNames(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("li p:first-child")).map(
    (p) => p.childNodes[0]?.textContent ?? "",
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
});

afterEach(() => {
  if (mounted) {
    const { root, container } = mounted;
    act(() => root.unmount());
    container.remove();
    mounted = null;
  }
  vi.useRealTimers();
});

describe("ModerationUsers", () => {
  it("lists users with their open items before anything is typed", async () => {
    searchUsers.mockResolvedValue(
      found(makeModerationUser({ name: "Gunnar", open_item_count: 2 })),
    );

    const container = await mountUsers();

    expect(searchUsers).toHaveBeenCalledWith("", 1);
    expect(listedNames(container)).toEqual(["Gunnar"]);
    expect(container.textContent).toContain("2 open items");
  });

  it("searches for what is typed", async () => {
    searchUsers
      .mockResolvedValueOnce(found(makeModerationUser({ name: "Anyone" })))
      .mockResolvedValueOnce(found(makeModerationUser({ name: "Sigrún" })));
    const container = await mountUsers();

    await search(container, "sig");

    expect(searchUsers).toHaveBeenLastCalledWith("sig", 1);
    expect(listedNames(container)).toEqual(["Sigrún"]);
  });

  it("has no page controls when everyone fits on one page", async () => {
    searchUsers.mockResolvedValue(found(makeModerationUser({ name: "Only" })));

    const container = await mountUsers();

    expect(button(container, "Next")).toBeUndefined();
  });

  it("moves to the next page of users and back", async () => {
    searchUsers
      .mockResolvedValueOnce(pageOf(2, 1, makeModerationUser({ name: "Newest" })))
      .mockResolvedValueOnce(pageOf(2, 2, makeModerationUser({ name: "Oldest" })))
      .mockResolvedValueOnce(pageOf(2, 1, makeModerationUser({ name: "Newest" })));
    const container = await mountUsers();
    expect(container.textContent).toContain("Page 1 of 2");
    expect(button(container, "Previous")!.disabled).toBe(true);

    await clickButton(container, "Next");

    expect(searchUsers).toHaveBeenLastCalledWith("", 2);
    expect(listedNames(container)).toEqual(["Oldest"]);
    expect(button(container, "Next")!.disabled).toBe(true);

    await clickButton(container, "Previous");

    expect(searchUsers).toHaveBeenLastCalledWith("", 1);
    expect(listedNames(container)).toEqual(["Newest"]);
  });

  it("starts a new search at the first page", async () => {
    searchUsers
      .mockResolvedValueOnce(pageOf(2, 1, makeModerationUser({ name: "Newest" })))
      .mockResolvedValueOnce(pageOf(2, 2, makeModerationUser({ name: "Oldest" })))
      .mockResolvedValueOnce(found(makeModerationUser({ name: "Sigrún" })));
    const container = await mountUsers();
    await clickButton(container, "Next");

    await search(container, "sig");

    expect(searchUsers).toHaveBeenLastCalledWith("sig", 1);
  });

  it("sets a user's trust level", async () => {
    const person = makeModerationUser({ name: "Bot" });
    searchUsers.mockResolvedValue(found(person));
    setTrustLevel.mockResolvedValue({ ...person, trust_level: "distrusted" });
    const container = await mountUsers();

    await chooseTrust(container, "Bot", "distrusted");

    expect(setTrustLevel).toHaveBeenCalledWith(person.id, "distrusted");
    expect(container.textContent).toContain("Bot is now Distrusted");
  });

  it("says so when nobody matches", async () => {
    searchUsers.mockResolvedValue(found());

    const container = await mountUsers();

    expect(container.textContent).toContain("No users found.");
  });

  it("links back to the queue", async () => {
    searchUsers.mockResolvedValue(found());

    const container = await mountUsers();

    expect(container.querySelector('a[href="/moderation"]')?.textContent).toBe(
      "Queue",
    );
  });
});
