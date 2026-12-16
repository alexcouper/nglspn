import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { ApiRequestError } from "@/lib/api/base";

vi.mock("@/lib/api", () => ({
  api: { auth: { startKenniVerification: vi.fn() } },
}));
vi.mock("@/lib/browser-navigation", () => ({ redirectBrowserTo: vi.fn() }));

const { api } = await import("@/lib/api");
const { redirectBrowserTo } = await import("@/lib/browser-navigation");
const { VerifyIdentityStep } = await import("./VerifyIdentityStep");

const KENNI_URL = "https://idp.kenni.is/naglasupan/oidc/auth?state=abc";
const START_BUTTON = "Verify with Kenni";

// --------------------------------------------------------------- factories

function apiError(status: number, detail = "nope") {
  return new ApiRequestError(detail, { detail }, status);
}

function startSucceeds(url = KENNI_URL) {
  vi.mocked(api.auth.startKenniVerification).mockResolvedValueOnce({ authorize_url: url });
}

function startFails(err: unknown) {
  vi.mocked(api.auth.startKenniVerification).mockRejectedValueOnce(err);
}

// ---------------------------------------------------------------- mounting

let root: Root | null = null;
let container: HTMLElement;

async function mountStep() {
  const onComplete = vi.fn();
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<VerifyIdentityStep onComplete={onComplete} />);
  });
  return { onComplete };
}

function startButton() {
  return [...container.querySelectorAll("button")].find((b) =>
    [START_BUTTON, "Opening Kenni..."].includes(b.textContent?.trim() ?? ""),
  ) as HTMLButtonElement;
}

async function clickStart() {
  await act(async () => {
    startButton().click();
  });
}

// ---------------------------------------------------------------- asserts

function expectAlert(text: string) {
  expect(container.querySelector('[role="alert"]')?.textContent).toBe(text);
}

function expectNoAlert() {
  expect(container.querySelector('[role="alert"]')).toBeNull();
}

function expectNoRedirect() {
  expect(redirectBrowserTo).not.toHaveBeenCalled();
}

function expectStartButtonReady() {
  expect(startButton().textContent).toBe(START_BUTTON);
  expect(startButton().disabled).toBe(false);
}

// ------------------------------------------------------------------ tests

describe("VerifyIdentityStep", () => {
  beforeEach(() => {
    vi.mocked(api.auth.startKenniVerification).mockReset();
    vi.mocked(redirectBrowserTo).mockReset();
  });

  afterEach(() => {
    act(() => root?.unmount());
    container.remove();
    root = null;
  });

  it("explains the one-time electronic ID check through Kenni", async () => {
    await mountStep();

    expect(container.textContent).toContain("Confirm your identity");
    expect(container.textContent).toContain("rafræn skilríki");
    expect(container.textContent).toContain("Auðkennisappið");
    expectStartButtonReady();
  });

  it("sends the browser to Kenni's authorize URL", async () => {
    startSucceeds();
    const { onComplete } = await mountStep();

    await clickStart();

    expect(api.auth.startKenniVerification).toHaveBeenCalledTimes(1);
    expect(redirectBrowserTo).toHaveBeenCalledWith(KENNI_URL);
    expect(onComplete).not.toHaveBeenCalled();
  });

  it("keeps the button disabled while the browser is leaving for Kenni", async () => {
    startSucceeds();
    await mountStep();

    await clickStart();

    expect(startButton().disabled).toBe(true);
  });

  it("tells the user to wait when start is rate-limited", async () => {
    startFails(apiError(429));
    await mountStep();

    await clickStart();

    expectAlert("Too many attempts. Wait a minute and try again.");
    expectNoRedirect();
    expectStartButtonReady();
  });

  it("says Kenni is not responding when start gets a 503", async () => {
    startFails(apiError(503));
    await mountStep();

    await clickStart();

    expectAlert("Kenni is not responding. Try again in a moment.");
    expectNoRedirect();
    expectStartButtonReady();
  });

  it("shows a generic message when start fails for another reason", async () => {
    startFails(new TypeError("Failed to fetch"));
    await mountStep();

    await clickStart();

    expectAlert("Couldn't start the check. Try again.");
    expectNoRedirect();
    expectStartButtonReady();
  });

  it("can be tried again after a failure", async () => {
    startFails(apiError(503));
    startSucceeds();
    await mountStep();

    await clickStart();
    await clickStart();

    expectNoAlert();
    expect(redirectBrowserTo).toHaveBeenCalledWith(KENNI_URL);
  });

  it("moves on without an error when the account is already verified", async () => {
    startFails(apiError(400, "Already verified"));
    const { onComplete } = await mountStep();

    await clickStart();

    expect(onComplete).toHaveBeenCalledTimes(1);
    expectNoAlert();
    expectNoRedirect();
  });

  it("moves on when Kenni has been switched off", async () => {
    startFails(apiError(404));
    const { onComplete } = await mountStep();

    await clickStart();

    expect(onComplete).toHaveBeenCalledTimes(1);
    expectNoRedirect();
  });
});
