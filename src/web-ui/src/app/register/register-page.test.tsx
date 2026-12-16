import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { User } from "@/lib/api";
import { makeUser } from "@/test/factories";

const { register, router } = vi.hoisted(() => ({
  register: vi.fn(),
  router: { push: vi.fn(), replace: vi.fn() },
}));

vi.mock("@/contexts/auth", () => ({ useAuth: () => ({ register }) }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(),
}));

const { default: RegisterPage } = await import("./page");

// --------------------------------------------------------------- factories

function newAccount(overrides: { email?: string; password?: string } = {}) {
  return { email: "new@example.com", password: "long-enough-password", ...overrides };
}

function registrationSucceeds(user: User = makeUser({ pending_onboarding_steps: ["verify-email"] })) {
  register.mockResolvedValueOnce(user);
}

// ---------------------------------------------------------------- mounting

let root: Root | null = null;
let container: HTMLElement;

async function mountPage() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<RegisterPage />);
  });
}

function typeInto(el: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!;
  setter.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

async function fillAndSubmit(account: { email: string; password: string }) {
  await act(async () => {
    typeInto(container.querySelector<HTMLInputElement>("#email")!, account.email);
    typeInto(container.querySelector<HTMLInputElement>("#password")!, account.password);
  });
  await act(async () => {
    container.querySelector("form")!.requestSubmit();
  });
}

// ---------------------------------------------------------------- asserts

function expectNoKennitalaField() {
  expect(container.querySelector('[name="kennitala"], #kennitala')).toBeNull();
  expect(container.textContent?.toLowerCase()).not.toContain("kennitala");
}

function expectNoMentionOfKenni() {
  expect(container.textContent?.toLowerCase()).not.toContain("kenni");
}

function expectRegisteredWith(account: { email: string; password: string }) {
  expect(register).toHaveBeenCalledTimes(1);
  expect(register.mock.calls[0]).toEqual([account.email, account.password]);
}

// ------------------------------------------------------------------ tests

beforeEach(() => {
  register.mockReset();
  router.push.mockReset();
});

afterEach(() => {
  act(() => root?.unmount());
  container.remove();
  root = null;
});

describe("RegisterPage", () => {
  it("asks for no kennitala and does not mention Kenni", async () => {
    await mountPage();

    expectNoKennitalaField();
    expectNoMentionOfKenni();
  });

  it("registers with only an email and a password", async () => {
    registrationSucceeds();
    await mountPage();
    const account = newAccount();

    await fillAndSubmit(account);

    expectRegisteredWith(account);
  });

  it("sends a new account on to onboarding", async () => {
    registrationSucceeds(makeUser({ pending_onboarding_steps: ["verify-email"] }));
    await mountPage();

    await fillAndSubmit(newAccount());

    expect(router.push).toHaveBeenCalledWith("/onboarding");
  });
});
