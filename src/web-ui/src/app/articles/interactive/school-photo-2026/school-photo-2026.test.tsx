import { afterEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { SchoolPhoto } from "./SchoolPhoto2026";
import { SNAPSHOT, type CastMember, type Competition, type Snapshot } from "./snapshot";
import { tileColour } from "./staging";

// next/font only works under Next's compiler.
vi.mock("./fonts", () => ({ fraunces: { variable: "", className: "" } }));

// ------------------------------------------------------------------ factories

function aCompetition(overrides: Partial<Competition> = {}): Competition {
  return { slug: "laukur", name: "Laukur", decidedOn: "2026-01-24", entries: 10, ...overrides };
}

function aProject(overrides: Partial<CastMember> = {}): CastMember {
  const slug = overrides.slug ?? "project";
  return {
    slug,
    title: slug,
    tagline: null,
    posted: "2026-03-01",
    url: `https://${slug}.is/`,
    tags: [],
    makers: [],
    tippedOffBy: null,
    icon: true,
    still: false,
    won: null,
    ...overrides,
  };
}

function aSnapshot(projects: CastMember[], competitions: Competition[] = []): Snapshot {
  return { year: 2026, assetBase: "/yir", competitions, projects };
}

// Three on the risers, one winner in the front row.
function smallStage() {
  return aSnapshot(
    [
      aProject({ slug: "gasvaktin", title: "Gasvaktin", posted: "2026-01-02" }),
      aProject({ slug: "loka-ord", title: "Loka-Orð", posted: "2026-01-03" }),
      aProject({ slug: "keep-is", title: "keep.is", posted: "2026-02-01", won: "selleri" }),
      aProject({ slug: "tensions", title: "Tensions", posted: "2026-02-04" }),
    ],
    [aCompetition({ slug: "selleri", name: "Sellerí", decidedOn: "2026-03-11", entries: 8 })],
  );
}

// ------------------------------------------------------------------ mounting

let mounted: { root: Root; container: HTMLElement } | null = null;

async function mountStage(snapshot: Snapshot) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => root.render(<SchoolPhoto snapshot={snapshot} />));
  mounted = { root, container };
  return container;
}

afterEach(() => {
  if (!mounted) return;
  const { root, container } = mounted;
  act(() => root.unmount());
  container.remove();
  mounted = null;
});

// ------------------------------------------------------------------ actions and queries

async function click(el: Element) {
  await act(async () => {
    el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });
}

async function press(el: Element, key: string) {
  await act(async () => {
    el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  });
}

function figures(container: HTMLElement): HTMLButtonElement[] {
  return [...container.querySelectorAll<HTMLButtonElement>("button[data-slug]")];
}

function figure(container: HTMLElement, slug: string): HTMLButtonElement {
  const found = container.querySelector<HTMLButtonElement>(`button[data-slug="${slug}"]`);
  if (!found) throw new Error(`no figure for ${slug}`);
  return found;
}

function spotlight(): HTMLDialogElement | null {
  return document.querySelector("dialog");
}

function openSpotlight(): HTMLDialogElement {
  const dialog = spotlight();
  if (!dialog?.open) throw new Error("the spotlight is not open");
  return dialog;
}

function buttonNamed(scope: Element, text: string): HTMLButtonElement {
  const found = [...scope.querySelectorAll("button")].find(
    (b) => b.textContent?.replace(/[‹›×]/g, "").trim() === text,
  );
  if (!found) throw new Error(`no button "${text}"`);
  return found;
}

function linkNamed(scope: Element, text: string): HTMLAnchorElement | undefined {
  return [...scope.querySelectorAll("a")].find((a) => a.textContent === text);
}

function expectSpotlightOn(title: string) {
  const dialog = openSpotlight();
  expect(dialog.querySelector("h2")?.textContent).toBe(title);
  expect(dialog.getAttribute("aria-labelledby")).toBe(dialog.querySelector("h2")?.id);
}

// ------------------------------------------------------------------ tests

describe("the 2026 school photo", () => {
  it("puts every project of the year on stage exactly once", async () => {
    const container = await mountStage(SNAPSHOT);

    const onStage = figures(container).map((b) => b.dataset.slug).sort();
    expect(onStage).toEqual(SNAPSHOT.projects.map((p) => p.slug).sort());
    expect(onStage).toHaveLength(88);
  });

  it("names the competition every one of the twelve winners won", async () => {
    const container = await mountStage(SNAPSHOT);

    const winnerLabels = figures(container)
      .map((b) => b.getAttribute("aria-label")!)
      .filter((label) => label.includes(", winner of "));
    expect(winnerLabels).toHaveLength(12);
    for (const competition of SNAPSHOT.competitions) {
      expect(winnerLabels.some((l) => l.endsWith(`winner of ${competition.name}`))).toBe(true);
    }
  });

  it("stands the winners in the front row after everyone else", async () => {
    const container = await mountStage(smallStage());

    expect(figures(container).map((b) => b.dataset.slug)).toEqual([
      "gasvaktin",
      "loka-ord",
      "tensions",
      "keep-is",
    ]);
    expect(figure(container, "keep-is").getAttribute("aria-label")).toBe(
      "keep.is, winner of Sellerí",
    );
  });

  it("gives a project without an icon its own coloured name card, the same on every render", async () => {
    const snapshot = aSnapshot([aProject({ slug: "udl", title: "udl", icon: false })]);
    const container = await mountStage(snapshot);

    const tile = figure(container, "udl").querySelector<HTMLElement>("[data-tile]")!;
    expect(tile.textContent).toBe("udl");
    expect(tile.querySelector("img")).toBeNull();
    expect(tile.style.background).toBe(hexToRgb(tileColour("udl")));
  });

  it("brings a selected project into the spotlight with what is known about it", async () => {
    const snapshot = aSnapshot([
      aProject({
        slug: "gluggavedur",
        title: "Gluggaveður",
        tagline: "Veðurapp fyrir Ísland",
        url: "https://www.gluggavedur.is/",
        tags: ["Kotlin", "Swift"],
        makers: ["Kristján Andri Gunnarsson"],
        posted: "2026-11-19",
      }),
    ]);
    const container = await mountStage(snapshot);

    await click(figure(container, "gluggavedur"));

    expectSpotlightOn("Gluggaveður");
    const dialog = openSpotlight();
    expect(dialog.textContent).toContain("Veðurapp fyrir Ísland");
    expect(dialog.textContent).toContain("Kristján Andri Gunnarsson");
    expect(dialog.textContent).toContain("Kotlin, Swift");
    expect(dialog.textContent).toContain("November 19, 2026");
    expect(linkNamed(dialog, "Open project page")?.getAttribute("href")).toBe("/projects/gluggavedur");
    expect(linkNamed(dialog, "Visit gluggavedur.is")?.getAttribute("href")).toBe(
      "https://www.gluggavedur.is/",
    );
  });

  it("credits whoever tipped off a project they did not make", async () => {
    const snapshot = aSnapshot([aProject({ slug: "erumferd-is", tippedOffBy: "Alex Couper" })]);
    const container = await mountStage(snapshot);

    await click(figure(container, "erumferd-is"));

    expect(openSpotlight().textContent).toContain("Tipped off byAlex Couper");
    expect(openSpotlight().textContent).not.toContain("Made by");
  });

  it("honours a winner with its competition, the size of the field and when it was decided", async () => {
    const container = await mountStage(smallStage());

    await click(figure(container, "keep-is"));

    const dialog = openSpotlight();
    expect(dialog.textContent).toContain("Winner of Sellerí");
    expect(dialog.textContent).toContain("Chosen from 8 entries, March 2026");
    expect(linkNamed(dialog, "See the Sellerí competition")?.getAttribute("href")).toBe(
      "/competitions/selleri",
    );
  });

  it("does not claim a competition for a project that won none", async () => {
    const container = await mountStage(smallStage());

    await click(figure(container, "tensions"));

    expect(openSpotlight().textContent).not.toContain("Winner of");
  });

  it("starts keyboard focus in the spotlight on its close button, not on a link", async () => {
    const container = await mountStage(smallStage());

    await click(figure(container, "loka-ord"));

    expect(document.activeElement).toBe(buttonNamed(openSpotlight(), "Close"));
  });

  it("closes the spotlight from its close button and returns focus to the figure", async () => {
    const container = await mountStage(smallStage());
    await click(figure(container, "loka-ord"));

    await click(buttonNamed(openSpotlight(), "Close"));

    expect(spotlight()).toBeNull();
    expect(document.activeElement).toBe(figure(container, "loka-ord"));
  });

  it("closes the spotlight with Escape", async () => {
    const container = await mountStage(smallStage());
    await click(figure(container, "loka-ord"));

    await press(openSpotlight(), "Escape");

    expect(spotlight()).toBeNull();
  });

  it("closes the spotlight when the darkened stage around it is clicked", async () => {
    const container = await mountStage(smallStage());
    await click(figure(container, "loka-ord"));

    await click(openSpotlight());

    expect(spotlight()).toBeNull();
  });

  it("steps through the cast in stage order with next and previous, wrapping at the ends", async () => {
    const container = await mountStage(smallStage());
    await click(figure(container, "tensions"));

    await click(buttonNamed(openSpotlight(), "Next"));
    expectSpotlightOn("keep.is");
    expect(openSpotlight().textContent).toContain("4 of 4");

    await click(buttonNamed(openSpotlight(), "Next"));
    expectSpotlightOn("Gasvaktin");

    await click(buttonNamed(openSpotlight(), "Previous"));
    expectSpotlightOn("keep.is");
  });

  it("steps with the arrow keys while the spotlight is open", async () => {
    const container = await mountStage(smallStage());
    await click(figure(container, "loka-ord"));

    await press(openSpotlight(), "ArrowRight");
    expectSpotlightOn("Tensions");

    await press(openSpotlight(), "ArrowLeft");
    await press(openSpotlight(), "ArrowLeft");
    expectSpotlightOn("Gasvaktin");
  });

  it("returns focus to the figure last shown, not the one first opened", async () => {
    const container = await mountStage(smallStage());
    await click(figure(container, "gasvaktin"));
    await press(openSpotlight(), "ArrowRight");

    await press(openSpotlight(), "Escape");

    expect(document.activeElement).toBe(figure(container, "loka-ord"));
  });

  it("is one tab stop, with arrow keys moving between figures", async () => {
    const container = await mountStage(smallStage());
    const tabbable = () => figures(container).filter((b) => b.tabIndex === 0);
    expect(tabbable().map((b) => b.dataset.slug)).toEqual(["gasvaktin"]);

    await press(figure(container, "gasvaktin"), "ArrowRight");
    expect(document.activeElement).toBe(figure(container, "loka-ord"));
    expect(tabbable().map((b) => b.dataset.slug)).toEqual(["loka-ord"]);

    await press(figure(container, "loka-ord"), "End");
    expect(document.activeElement).toBe(figure(container, "keep-is"));

    await press(figure(container, "keep-is"), "Home");
    expect(document.activeElement).toBe(figure(container, "gasvaktin"));
  });

  it("moves between rows with up and down", async () => {
    const container = await mountStage(SNAPSHOT);
    const first = figures(container)[0];

    await press(first, "ArrowDown");

    const below = document.activeElement as HTMLButtonElement;
    expect(below).not.toBe(first);
    expect(below.dataset.slug).not.toBe(figures(container)[1].dataset.slug);

    await press(below, "ArrowUp");
    expect(document.activeElement).toBe(first);
  });
});

function hexToRgb(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgb(${r}, ${g}, ${b})`;
}
