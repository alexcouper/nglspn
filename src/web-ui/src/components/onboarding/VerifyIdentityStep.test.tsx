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
const START_BUTTON = "Authenticate with electronic ID via kenni.is";
const STARTING_BUTTON = "Opening kenni.is...";
const WHY_TOGGLE = "Why we ask";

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
    [START_BUTTON, STARTING_BUTTON].includes(b.textContent?.trim() ?? ""),
  ) as HTMLButtonElement;
}

async function clickStart() {
  await act(async () => {
    startButton().click();
  });
}

function buttonNamed(name: string) {
  return [...container.querySelectorAll("button")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent?.trim()) === name,
  ) as HTMLButtonElement;
}

function whyToggle() {
  return buttonNamed(WHY_TOGGLE);
}

function whyPanel() {
  return document.getElementById(whyToggle().getAttribute("aria-controls")!)!;
}

async function click(element: HTMLElement) {
  await act(async () => {
    element.click();
  });
}

async function pressEscape() {
  await act(async () => {
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  });
}

async function pointerDownOn(element: HTMLElement) {
  await act(async () => {
    element.dispatchEvent(new Event("pointerdown", { bubbles: true }));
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

function numberedReasons() {
  return [...whyPanel().querySelectorAll("ol > li")].map((li) => li.textContent);
}

function expectWhyOpen() {
  expect(whyToggle().getAttribute("aria-expanded")).toBe("true");
  expect(whyPanel().hidden).toBe(false);
}

function expectWhyClosed() {
  expect(whyToggle().getAttribute("aria-expanded")).toBe("false");
  expect(whyPanel().hidden).toBe(true);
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

  it("asks the user to authenticate with electronic ID via kenni.is", async () => {
    await mountStep();

    expect(container.querySelector("h1")?.textContent).toBe("Confirm identity");
    expectStartButtonReady();
  });

  it("keeps the reasons behind a closed why-we-ask toggle", async () => {
    await mountStep();

    expectWhyClosed();
  });

  it("opens the two numbered reasons, the storage note and the privacy link from the toggle", async () => {
    await mountStep();

    await click(whyToggle());

    expectWhyOpen();
    expect(numberedReasons()).toEqual([
      "To confirm you have a connection to Iceland.",
      "To make sure each person has only one account.",
    ]);
    expect(whyPanel().textContent).toContain(
      "We store your kennitala and never show it to other users.",
    );
    expect(whyPanel().querySelector("a")?.getAttribute("href")).toBe("/privacy");
    expect(whyPanel().querySelector("a")?.textContent).toBe("Privacy policy");
  });

  it.each([
    ["pressing the toggle again", () => click(whyToggle())],
    ["the close button", () => click(buttonNamed("Close"))],
    ["Escape", () => pressEscape()],
    ["a tap outside", () => pointerDownOn(container.querySelector("h1")!)],
  ])("closes the reasons with %s", async (_how, close) => {
    await mountStep();
    await click(whyToggle());

    await close();

    expectWhyClosed();
  });

  it("returns focus to the toggle when the reasons are closed with Escape", async () => {
    await mountStep();
    await click(whyToggle());

    await pressEscape();

    expect(document.activeElement).toBe(whyToggle());
  });

  it("stays open when the reasons themselves are clicked", async () => {
    await mountStep();
    await click(whyToggle());

    await pointerDownOn(whyPanel());

    expectWhyOpen();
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

  it("says kenni.is is not responding when start gets a 503", async () => {
    startFails(apiError(503));
    await mountStep();

    await clickStart();

    expectAlert("kenni.is is not responding. Try again in a moment.");
    expectNoRedirect();
    expectStartButtonReady();
  });

  it("shows a generic message when start fails for another reason", async () => {
    startFails(new TypeError("Failed to fetch"));
    await mountStep();

    await clickStart();

    expectAlert("Couldn't open kenni.is. Try again.");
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
