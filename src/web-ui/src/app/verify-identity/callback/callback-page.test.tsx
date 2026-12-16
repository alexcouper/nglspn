import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { User } from "@/lib/api";
import { ApiRequestError, AuthExpiredError } from "@/lib/api/base";
import { makeUser } from "@/test/factories";

const { authState, router, search, apiState } = vi.hoisted(() => ({
  authState: {
    value: {
      user: null as User | null,
      isLoading: false,
      isAuthenticated: true,
      refreshUser: vi.fn(),
      logout: vi.fn(),
    },
  },
  router: { replace: vi.fn(), push: vi.fn() },
  search: { params: new URLSearchParams() },
  apiState: { hasToken: true },
}));

vi.mock("@/contexts/auth", () => ({ useAuth: () => authState.value }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => search.params,
}));
vi.mock("@/lib/api", () => ({
  api: {
    isAuthenticated: () => apiState.hasToken,
    auth: { completeKenniVerification: vi.fn() },
  },
}));

const { api } = await import("@/lib/api");
const { SITE_EMAIL } = await import("@/lib/constants");
const { default: CallbackPage } = await import("./page");

// --------------------------------------------------------------- factories

// The page shares one request per state for the life of the module, so each
// test needs a state of its own.
let stateCounter = 0;

function kenniReturn(overrides: Record<string, string> = {}) {
  stateCounter += 1;
  return { code: `code-${stateCounter}`, state: `state-${stateCounter}`, ...overrides };
}

function landWith(params: Record<string, string>) {
  search.params = new URLSearchParams(params);
}

function loggedInAs(user: User = makeUser({ pending_onboarding_steps: ["verify-identity"] })) {
  authState.value = { ...authState.value, user, isLoading: false, isAuthenticated: true };
  apiState.hasToken = true;
}

function stillHydrating() {
  authState.value = { ...authState.value, user: null, isLoading: true, isAuthenticated: false };
  apiState.hasToken = false;
}

function loggedOut() {
  authState.value = { ...authState.value, user: null, isLoading: false, isAuthenticated: false };
  apiState.hasToken = false;
}

function apiError(status: number, detail = "nope") {
  return new ApiRequestError(detail, { detail }, status);
}

function callbackSucceeds(user: User = makeUser()) {
  vi.mocked(api.auth.completeKenniVerification).mockResolvedValueOnce(user);
}

function callbackFails(err: unknown) {
  vi.mocked(api.auth.completeKenniVerification).mockRejectedValueOnce(err);
}

// ---------------------------------------------------------------- mounting

let root: Root | null = null;
let container: HTMLElement;

async function renderPage({ strict = false } = {}) {
  const page = strict ? (
    <StrictMode>
      <CallbackPage />
    </StrictMode>
  ) : (
    <CallbackPage />
  );
  await act(async () => {
    root!.render(page);
  });
}

async function mountPage(options: { strict?: boolean } = {}) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await renderPage(options);
}

async function remountPage() {
  act(() => root!.unmount());
  root = createRoot(container);
  await renderPage();
}

function buttonNamed(label: string) {
  return [...container.querySelectorAll("button")].find(
    (b) => b.textContent?.trim() === label,
  ) as HTMLButtonElement | undefined;
}

function linkNamed(label: string) {
  return [...container.querySelectorAll("a")].find(
    (a) => a.textContent?.trim() === label,
  ) as HTMLAnchorElement | undefined;
}

// ---------------------------------------------------------------- asserts

function expectCallbackPostedOnceWith(code: string, state: string) {
  expect(api.auth.completeKenniVerification).toHaveBeenCalledTimes(1);
  expect(api.auth.completeKenniVerification).toHaveBeenCalledWith(code, state);
}

function expectNoCallbackPost() {
  expect(api.auth.completeKenniVerification).not.toHaveBeenCalled();
}

function expectProblem(text: string) {
  expect(container.querySelector('[role="alert"]')?.textContent).toBe(text);
}

function expectNoProblem() {
  expect(container.querySelector('[role="alert"]')).toBeNull();
}

function expectStartAgainLinkToOnboarding() {
  expect(linkNamed("Try again")?.getAttribute("href")).toBe("/onboarding");
}

function expectRedirectedTo(path: string) {
  expect(router.replace).toHaveBeenCalledTimes(1);
  expect(router.replace).toHaveBeenCalledWith(path);
}

// ------------------------------------------------------------------ tests

describe("/verify-identity/callback", () => {
  beforeEach(() => {
    vi.mocked(api.auth.completeKenniVerification).mockReset();
    authState.value.refreshUser = vi.fn().mockResolvedValue(null);
    authState.value.logout = vi.fn().mockResolvedValue(undefined);
    router.replace.mockReset();
    router.push.mockReset();
    loggedInAs();
  });

  afterEach(() => {
    act(() => root?.unmount());
    container.remove();
    root = null;
  });

  describe("when Kenni returns a code", () => {
    it("posts the code and state and continues to the next onboarding step", async () => {
      const kenni = kenniReturn();
      landWith(kenni);
      const verified = makeUser({ pending_onboarding_steps: ["complete-profile"] });
      callbackSucceeds(verified);
      authState.value.refreshUser = vi.fn().mockResolvedValue(verified);

      await mountPage();

      expectCallbackPostedOnceWith(kenni.code, kenni.state);
      expect(authState.value.refreshUser).toHaveBeenCalled();
      expectRedirectedTo("/onboarding");
      expectNoProblem();
    });

    it("goes to the normal destination when onboarding is finished", async () => {
      landWith(kenniReturn());
      const verified = makeUser({ pending_onboarding_steps: [] });
      callbackSucceeds(verified);
      authState.value.refreshUser = vi.fn().mockResolvedValue(verified);

      await mountPage();

      expectRedirectedTo("/my-projects");
    });

    it("routes on the callback's own user when refreshing the user fails", async () => {
      landWith(kenniReturn());
      callbackSucceeds(makeUser({ pending_onboarding_steps: [] }));
      authState.value.refreshUser = vi.fn().mockRejectedValue(new TypeError("offline"));

      await mountPage();

      expectRedirectedTo("/my-projects");
    });

    it("posts only once under strict mode's double-run effects", async () => {
      const kenni = kenniReturn();
      landWith(kenni);
      callbackSucceeds();

      await mountPage({ strict: true });

      expectCallbackPostedOnceWith(kenni.code, kenni.state);
      expect(router.replace).toHaveBeenCalledTimes(1);
    });

    it("posts only once when the page remounts with the same state", async () => {
      const kenni = kenniReturn();
      landWith(kenni);
      callbackFails(apiError(400));

      await mountPage();
      await remountPage();

      expectCallbackPostedOnceWith(kenni.code, kenni.state);
      expectProblem("The check didn't go through. Start it again.");
    });
  });

  describe("while the session is still being restored", () => {
    it("waits, then posts once the user has loaded", async () => {
      const kenni = kenniReturn();
      landWith(kenni);
      stillHydrating();
      callbackSucceeds();

      await mountPage();
      expectNoCallbackPost();
      expectNoProblem();
      expect(container.textContent).toContain("Confirming your identity...");

      loggedInAs();
      await renderPage();

      expectCallbackPostedOnceWith(kenni.code, kenni.state);
    });

    it("posts with a stored token even if the user could not be loaded", async () => {
      const kenni = kenniReturn();
      landWith(kenni);
      loggedOut();
      apiState.hasToken = true;
      callbackSucceeds();

      await mountPage();

      expectCallbackPostedOnceWith(kenni.code, kenni.state);
    });
  });

  describe("when the user is not logged in", () => {
    it("asks them to log in and does not post", async () => {
      landWith(kenniReturn());
      loggedOut();

      await mountPage();

      expectNoCallbackPost();
      expectProblem("You need to be logged in to finish the check. Log in and start it again.");
      expect(linkNamed("Log in")?.getAttribute("href")).toBe("/login");
    });

    it("asks them to log in when the session ends during the post", async () => {
      landWith(kenniReturn());
      callbackFails(new AuthExpiredError());

      await mountPage();

      expectProblem("You need to be logged in to finish the check. Log in and start it again.");
    });
  });

  describe("when Kenni does not return a code", () => {
    it("says the check was cancelled when Kenni returns an error", async () => {
      landWith({ error: "access_denied", state: "state-x" });

      await mountPage();

      expectNoCallbackPost();
      expectProblem("The electronic ID sign-in was cancelled. Nothing was changed.");
      expectStartAgainLinkToOnboarding();
    });

    it("says the link is incomplete when code is missing", async () => {
      landWith({ state: "state-y" });

      await mountPage();

      expectNoCallbackPost();
      expectProblem("The electronic ID answer is missing from this link. Start the check again.");
      expectStartAgainLinkToOnboarding();
    });

    it("says the link is incomplete when state is missing", async () => {
      landWith({ code: "code-z" });

      await mountPage();

      expectNoCallbackPost();
      expectProblem("The electronic ID answer is missing from this link. Start the check again.");
    });
  });

  describe("when the backend refuses the callback", () => {
    it("says the kennitala already has an account, with a way to contact us", async () => {
      landWith(kenniReturn());
      callbackFails(apiError(409, "This kennitala already has an account."));

      await mountPage();

      expectProblem("This kennitala already has an account.");
      expect(container.textContent).toContain("Log in to that account instead");
      expect(linkNamed("contact us")?.getAttribute("href")).toBe(`mailto:${SITE_EMAIL}`);
      expect(router.replace).not.toHaveBeenCalled();
    });

    it("logs out and goes to login when they choose to switch account", async () => {
      landWith(kenniReturn());
      callbackFails(apiError(409));
      await mountPage();

      await act(async () => {
        buttonNamed("Log out")!.click();
      });

      expect(authState.value.logout).toHaveBeenCalledTimes(1);
      expectRedirectedTo("/login");
    });

    it("offers to start again after a generic failure", async () => {
      landWith(kenniReturn());
      callbackFails(apiError(400, "Identity verification failed. Please try again."));

      await mountPage();

      expectProblem("The check didn't go through. Start it again.");
      expectStartAgainLinkToOnboarding();
    });

    it("says kenni.is is not responding on a 503 and offers to start again", async () => {
      landWith(kenniReturn());
      callbackFails(apiError(503));

      await mountPage();

      expectProblem("kenni.is is not responding. Start the check again in a moment.");
      expectStartAgainLinkToOnboarding();
    });

    it("continues past the step when the account turns out to be verified already", async () => {
      landWith(kenniReturn());
      callbackFails(apiError(400, "Identity already verified"));
      const verifiedElsewhere = makeUser({
        identity_verified_at: "2026-12-16T12:00:00Z",
        pending_onboarding_steps: [],
      });
      authState.value.refreshUser = vi.fn().mockResolvedValue(verifiedElsewhere);

      await mountPage();

      expectRedirectedTo("/my-projects");
      expectNoProblem();
    });

    it("shows the failure when refreshing the user finds them still unverified", async () => {
      landWith(kenniReturn());
      callbackFails(apiError(400));
      authState.value.refreshUser = vi
        .fn()
        .mockResolvedValue(makeUser({ identity_verified_at: null }));

      await mountPage();

      expectProblem("The check didn't go through. Start it again.");
      expect(router.replace).not.toHaveBeenCalled();
    });

    it("treats a network failure as a generic failure", async () => {
      landWith(kenniReturn());
      callbackFails(new TypeError("Failed to fetch"));

      await mountPage();

      expectProblem("The check didn't go through. Start it again.");
      expectStartAgainLinkToOnboarding();
    });
  });
});
