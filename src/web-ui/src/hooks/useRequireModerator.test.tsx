import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { User } from "@/lib/api";
import { makeUser } from "@/test/factories";
import { useRequireModerator } from "./useRequireModerator";

const { state, notFound } = vi.hoisted(() => ({
  state: { isReady: true, isLoading: false, user: null as User | null },
  // The real one throws to Next's not-found boundary; recording the call is
  // enough here.
  notFound: vi.fn(),
}));

vi.mock("next/navigation", () => ({ notFound }));
vi.mock("./useRequireAuth", () => ({
  useRequireAuth: () => ({ isReady: state.isReady, isLoading: state.isLoading }),
}));
vi.mock("@/contexts/auth", () => ({ useAuth: () => ({ user: state.user }) }));

let rendered: { root: Root; container: HTMLElement } | null = null;

function Page() {
  const { isReady } = useRequireModerator();
  return <span data-ready={String(isReady)} />;
}

function isReady(): boolean {
  return rendered?.container.querySelector("span")?.dataset.ready === "true";
}

async function render() {
  const container = document.createElement("div");
  const root = createRoot(container);
  await act(async () => root.render(<Page />));
  rendered = { root, container };
}

beforeEach(() => {
  vi.clearAllMocks();
  Object.assign(state, { isReady: true, isLoading: false, user: null });
});

afterEach(() => {
  if (rendered) act(() => rendered!.root.unmount());
  rendered = null;
});

describe("useRequireModerator", () => {
  it("lets a moderator in", async () => {
    state.user = makeUser({ is_moderator: true });

    await render();

    expect(isReady()).toBe(true);
    expect(notFound).not.toHaveBeenCalled();
  });

  it("shows anyone else the not-found page", async () => {
    state.user = makeUser({ is_moderator: false });

    await render();

    expect(notFound).toHaveBeenCalled();
    expect(isReady()).toBe(false);
  });

  it("waits while the user is still loading", async () => {
    Object.assign(state, { isLoading: true, user: null });

    await render();

    expect(isReady()).toBe(false);
    expect(notFound).not.toHaveBeenCalled();
  });
});
