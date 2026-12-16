import { afterEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { User } from "@/lib/api";
import { makeUser } from "@/test/factories";
import { Navigation } from "./Navigation";
import { UserMenu } from "./UserMenu";

const { authState } = vi.hoisted(() => ({
  authState: { user: null as User | null },
}));

vi.mock("@/contexts/auth", () => ({
  useAuth: () => ({
    user: authState.user,
    isAuthenticated: true,
    isLoading: false,
    logout: vi.fn(),
  }),
}));

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));

// The bell polls notifications; it has nothing to do with this menu item.
vi.mock("./NotificationsBell", () => ({ NotificationsBell: () => null }));

let mounted: { root: Root; container: HTMLElement } | null = null;

afterEach(() => {
  if (mounted) {
    const { root, container } = mounted;
    act(() => root.unmount());
    container.remove();
    mounted = null;
  }
});

async function mount(element: React.ReactElement, user: User) {
  authState.user = user;
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => root.render(element));
  mounted = { root, container };
  return container;
}

async function click(element: Element) {
  await act(async () => {
    (element as HTMLElement).click();
  });
}

function moderationLink(container: HTMLElement) {
  return container.querySelector('a[href="/moderation"]');
}

async function openUserMenu(user: User) {
  const container = await mount(<UserMenu />, user);
  await click(container.querySelector('button[aria-label="User menu"]')!);
  return container;
}

async function openMobileMenu(user: User) {
  const container = await mount(<Navigation />, user);
  await click(container.querySelector('button[aria-label="Open menu"]')!);
  return container;
}

const moderator = () => makeUser({ is_moderator: true });
const member = () => makeUser({ is_moderator: false });

describe("the Moderation menu item", () => {
  it("is in the user menu for a moderator", async () => {
    const container = await openUserMenu(moderator());

    expect(moderationLink(container)?.textContent).toBe("Moderation");
  });

  it("is not in the user menu for anyone else", async () => {
    const container = await openUserMenu(member());

    expect(moderationLink(container)).toBeNull();
  });

  it("is in the mobile menu for a moderator", async () => {
    const container = await openMobileMenu(moderator());

    expect(moderationLink(container)?.textContent).toBe("Moderation");
  });

  it("is not in the mobile menu for anyone else", async () => {
    const container = await openMobileMenu(member());

    expect(moderationLink(container)).toBeNull();
  });
});
