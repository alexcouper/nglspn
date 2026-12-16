import { describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import ReactMarkdown from "react-markdown";
import rehypePrismPlus from "rehype-prism-plus";
import rehypeRaw from "rehype-raw";
import rehypeSanitize from "rehype-sanitize";
import remarkDirective from "remark-directive";
import remarkGfm from "remark-gfm";

import type { Article, Project } from "@/lib/api";

import { ArticleRenderContent } from "./ArticleRenderContent";
import { projectContainer } from "./container";
import type { InteractiveBlockProps } from "./interactive/types";
import { leadingInteractive } from "./leading-interactive";
import { remarkGallery } from "./remark-gallery";
import { articleSanitizeSchema } from "./sanitize-schema";

// A stand-in for the registry, so these tests do not depend on any real
// block. `fake-stage` shows its fallback inside a marked region, so a test can
// tell "the fallback was passed in" from "the fallback leaked around it".
vi.mock("./interactive/registry", () => ({
  INTERACTIVE_BLOCKS: {
    "fake-stage": {
      component: function FakeStage({ fallback }: InteractiveBlockProps) {
        return (
          <section data-testid="fake-stage">
            <div data-testid="fake-stage-fallback">{fallback}</div>
          </section>
        );
      },
    },
  },
}));

vi.mock("@/contexts/auth", () => ({
  useAuth: () => ({ isAuthenticated: false, isLoading: false }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/",
}));
vi.mock("@/contexts/notifications", () => ({
  useNotifications: () => ({
    markArticleRead: vi.fn().mockResolvedValue(undefined),
  }),
}));

// ----------------------------------------------------------------- factories

function interactiveMarkdown(name: string, content: string): string {
  return `Before the block.\n\n:::interactive{name="${name}"}\n${content}\n:::\n\nAfter the block.\n`;
}

const STAGE_PHOTO = "![88 projects on stage](https://cdn.example/stage.jpg)";

const COVER = "https://cdn.example/cover.jpg";

function anArticle(body: string, overrides: Partial<Article> = {}): Article {
  return {
    id: "a-1",
    title: "School photo",
    body,
    summary: "",
    summary_display: "",
    slug: "school-photo",
    state: "published",
    published_at: "2026-10-02T09:00:00Z",
    channel: null,
    author: null,
    listing_image_url: null,
    listing_crop: null,
    ...overrides,
  } as unknown as Article;
}

function aProject(): Project {
  return { id: "p-1", slug: "p", title: "P", images: [] } as unknown as Project;
}

// ------------------------------------------------------------------ mounting

async function mountArticle(article: Article) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  let root!: Root;
  await act(async () => {
    root = createRoot(container);
    root.render(
      <ArticleRenderContent
        container={projectContainer(aProject())}
        article={article}
        origin={{ kind: "discover", href: "/projects" }}
        onward={null}
        articleCount={1}
        channelCount={1}
      />,
    );
  });
  const unmount = () => {
    act(() => root.unmount());
    container.remove();
  };
  return {
    page: container.querySelector("article")!,
    // The prose column's markdown: the last one, as a block's own fallback
    // may be markdown too.
    body: [...container.querySelectorAll(".markdown-article")].at(-1)!,
    unmount,
  };
}

function mountArticleBody(body: string) {
  return mountArticle(anArticle(body));
}

// The read pipeline up to sanitisation, with no component overrides, so a
// test sees exactly which elements and attributes survive the allowlist.
function sanitisedHtml(markdown: string): string {
  return renderToStaticMarkup(
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkDirective, remarkGallery]}
      rehypePlugins={[
        rehypeRaw,
        [rehypePrismPlus, { ignoreMissing: true }],
        [rehypeSanitize, articleSanitizeSchema],
      ]}
    >
      {markdown}
    </ReactMarkdown>,
  );
}

function leadingMarkdown(name: string, content = "", after = "The story."): string {
  return `:::interactive{name="${name}"}\n${content}${content ? "\n" : ""}:::\n\n${after}\n`;
}

function aCoveredArticle(body: string): Article {
  return anArticle(body, { listing_image_url: COVER });
}

// ------------------------------------------------------------------ asserts

function coverImages(root: Element): Element[] {
  return [...root.querySelectorAll('[data-testid="article-listing-image"]')];
}

function expectStageInCoverSlot(page: Element, body: Element) {
  const stage = fakeStage(page);
  expect(stage).not.toBeNull();
  expect(body.contains(stage)).toBe(false);
  expect(page.querySelector('[data-testid="article-lead"]')?.contains(stage)).toBe(true);
}

function expectCoverOnlyAsStandIn(page: Element) {
  const covers = coverImages(page);
  expect(covers).toHaveLength(1);
  expect(
    page.querySelector('[data-testid="fake-stage-fallback"]')?.contains(covers[0]),
  ).toBe(true);
}

function expectCoverAboveProse(page: Element, body: Element) {
  const covers = coverImages(page);
  expect(covers).toHaveLength(1);
  expect(covers[0].closest("figure")).not.toBeNull();
  expect(body.contains(covers[0])).toBe(false);
}

function fakeStage(body: Element): Element | null {
  return body.querySelector('[data-testid="fake-stage"]');
}

function expectNoFenceText(body: Element) {
  expect(body.textContent).not.toContain(":::");
  expect(body.textContent).not.toContain("interactive");
}

function expectFallbackShownInColumn(body: Element) {
  expect(fakeStage(body)).toBeNull();
  expect(body.querySelector(".article-interactive")).toBeNull();
  expect(body.querySelector('img[alt="88 projects on stage"]')).not.toBeNull();
  expectNoFenceText(body);
}

// -------------------------------------------------------------------- tests

describe("interactive blocks in the read view", () => {
  it("mounts the registered block in place of the :::interactive container", async () => {
    const { body, unmount } = await mountArticleBody(
      interactiveMarkdown("fake-stage", STAGE_PHOTO),
    );

    expect(fakeStage(body)).not.toBeNull();
    expectNoFenceText(body);

    unmount();
  });

  it("passes the container's rendered markdown to the block as its fallback", async () => {
    const { body, unmount } = await mountArticleBody(
      interactiveMarkdown("fake-stage", `${STAGE_PHOTO}\n\nThe *whole* school.`),
    );
    const fallback = body.querySelector('[data-testid="fake-stage-fallback"]')!;

    expect(fallback.querySelector("img")?.getAttribute("src")).toBe(
      "https://cdn.example/stage.jpg",
    );
    expect(fallback.querySelector("em")?.textContent).toBe("whole");

    unmount();
  });

  it("puts the block in the full-bleed wrapper and leaves the prose around it alone", async () => {
    const { body, unmount } = await mountArticleBody(
      interactiveMarkdown("fake-stage", STAGE_PHOTO),
    );
    const wrapper = body.querySelector(".article-interactive")!;

    expect(wrapper.getAttribute("data-interactive")).toBe("fake-stage");
    expect(wrapper.contains(fakeStage(body))).toBe(true);
    expect(wrapper.textContent).not.toContain("Before the block.");
    expect(body.textContent).toContain("Before the block.");
    expect(body.textContent).toContain("After the block.");

    unmount();
  });

  it("clips the article sideways so the full-bleed block cannot scroll the page", async () => {
    const { body, unmount } = await mountArticleBody(
      interactiveMarkdown("fake-stage", STAGE_PHOTO),
    );

    expect(body.closest("article")?.classList).toContain("overflow-x-clip");

    unmount();
  });

  it("renders only the fallback for a name that is not registered", async () => {
    const { body, unmount } = await mountArticleBody(
      interactiveMarkdown("no-such-block", STAGE_PHOTO),
    );

    expectFallbackShownInColumn(body);

    unmount();
  });

  it.each([
    ["a name that is not a slug", '{name="../Fake Stage"}'],
    ["no name at all", ""],
    ["a name the registry only inherits", '{name="constructor"}'],
  ])("renders only the fallback for %s", async (_, attributes) => {
    const { body, unmount } = await mountArticleBody(
      `:::interactive${attributes}\n${STAGE_PHOTO}\n:::\n`,
    );

    expectFallbackShownInColumn(body);

    unmount();
  });

  it("drops a directive label rather than showing it as content", async () => {
    const { page, unmount } = await mountArticleBody(
      `:::interactive[Stage label]{name="fake-stage"}\n${STAGE_PHOTO}\n:::\n`,
    );

    expect(fakeStage(page)).not.toBeNull();
    expect(page.textContent).not.toContain("Stage label");

    unmount();
  });

  it("still handles directives nested in the fallback", async () => {
    const { page, unmount } = await mountArticleBody(
      '::::interactive{name="fake-stage"}\n:::gallery\n![One](a.svg)\n\n![Two](b.svg)\n:::\n::::\n',
    );

    expect(fakeStage(page)?.querySelector(".article-gallery")).not.toBeNull();

    unmount();
  });

  it("still handles directives nested in the fallback of a block with no usable name", async () => {
    const { body, unmount } = await mountArticleBody(
      "::::interactive\n:::gallery\n![One](a.svg)\n\n![Two](b.svg)\n:::\n::::\n",
    );

    expect(body.querySelector(".article-gallery")).not.toBeNull();
    expectNoFenceText(body);

    unmount();
  });
});

describe("interactive blocks through sanitisation", () => {
  it("keeps the wrapper and its name and nothing else", () => {
    const html = sanitisedHtml(interactiveMarkdown("fake-stage", "Hello"));

    expect(html).toContain('<div data-interactive="fake-stage"><p>Hello</p></div>');
  });

  it("strips a hand-written data-interactive whose value is not a slug", () => {
    const html = sanitisedHtml(
      '<div data-interactive="x onload=alert(1)">Hello</div>',
    );

    expect(html).not.toContain("data-interactive");
    expect(html).toContain("Hello");
  });

  it("does not let other data attributes through on the back of it", () => {
    const html = sanitisedHtml(
      '<div data-interactive="fake-stage" data-other="x" class="fixed inset-0">Hello</div>',
    );

    expect(html).toContain('data-interactive="fake-stage"');
    expect(html).not.toContain("data-other");
    expect(html).not.toContain("fixed");
  });

  it("does not allow data-interactive on elements other than div", () => {
    const html = sanitisedHtml('<span data-interactive="fake-stage">Hi</span>');

    expect(html).not.toContain("data-interactive");
  });
});

describe("an interactive block that opens the article", () => {
  it("takes the cover's place above the prose", async () => {
    const { page, body, unmount } = await mountArticle(
      aCoveredArticle(leadingMarkdown("fake-stage")),
    );

    expectStageInCoverSlot(page, body);
    expect(page.querySelector("figure")).toBeNull();

    unmount();
  });

  it("shows the cover as the block's stand-in when the block is empty", async () => {
    const { page, unmount } = await mountArticle(
      aCoveredArticle(leadingMarkdown("fake-stage")),
    );

    expectCoverOnlyAsStandIn(page);

    unmount();
  });

  it("prefers the author's own stand-in to the cover", async () => {
    const { page, unmount } = await mountArticle(
      aCoveredArticle(leadingMarkdown("fake-stage", STAGE_PHOTO)),
    );
    const fallback = page.querySelector('[data-testid="fake-stage-fallback"]')!;

    expect(fallback.querySelector('img[alt="88 projects on stage"]')).not.toBeNull();
    expect(coverImages(page)).toHaveLength(0);

    unmount();
  });

  it("renders the rest of the body in the prose column, without the block", async () => {
    const { body, unmount } = await mountArticle(
      aCoveredArticle(leadingMarkdown("fake-stage", "", "After the block.")),
    );

    expect(body.textContent).toContain("After the block.");
    expect(fakeStage(body)).toBeNull();
    expectNoFenceText(body);

    unmount();
  });

  it("puts the title ahead of the block in the document", async () => {
    const { page, unmount } = await mountArticle(
      aCoveredArticle(leadingMarkdown("fake-stage")),
    );
    const h1 = page.querySelector("h1")!;

    expect(
      h1.compareDocumentPosition(fakeStage(page)!) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    unmount();
  });

  it("leaves a block that is not first in the prose, and the cover above it", async () => {
    const { page, body, unmount } = await mountArticle(
      aCoveredArticle(interactiveMarkdown("fake-stage", STAGE_PHOTO)),
    );

    expect(body.contains(fakeStage(page))).toBe(true);
    expectCoverAboveProse(page, body);

    unmount();
  });

  it("leaves a leading block with an unregistered name to render as its content", async () => {
    const { page, body, unmount } = await mountArticle(
      aCoveredArticle(leadingMarkdown("no-such-block", STAGE_PHOTO)),
    );

    expectFallbackShownInColumn(body);
    expectCoverAboveProse(page, body);

    unmount();
  });
});

describe("finding the leading block", () => {
  it("splits the block from the body that follows it", () => {
    const lead = leadingInteractive(leadingMarkdown("fake-stage", STAGE_PHOTO, "After."));

    expect(lead?.name).toBe("fake-stage");
    expect(lead?.content).toBe(STAGE_PHOTO);
    expect(lead?.rest.trim()).toBe("After.");
  });

  it("finds a block preceded by blank lines", () => {
    expect(leadingInteractive(`\n\n${leadingMarkdown("fake-stage")}`)?.name).toBe(
      "fake-stage",
    );
  });

  it("gives an empty block empty content", () => {
    expect(leadingInteractive(leadingMarkdown("fake-stage"))?.content).toBe("");
  });

  it("leaves the label out of the content", () => {
    const lead = leadingInteractive(
      `:::interactive[Stage label]{name="fake-stage"}\n${STAGE_PHOTO}\n:::\n`,
    );

    expect(lead?.content).toBe(STAGE_PHOTO);
  });

  it("keeps nested directives in the content whole", () => {
    const gallery = ":::gallery\n![One](a.svg)\n:::";
    const lead = leadingInteractive(
      `::::interactive{name="fake-stage"}\n${gallery}\n::::\n\nAfter.\n`,
    );

    expect(lead?.content).toBe(gallery);
    expect(lead?.rest.trim()).toBe("After.");
  });

  it.each([
    ["a block after a paragraph", interactiveMarkdown("fake-stage", STAGE_PHOTO)],
    ["an unregistered name", leadingMarkdown("no-such-block")],
    ["a block with no name", ":::interactive\n:::\n"],
    ["a gallery", ":::gallery\n![One](a.svg)\n:::\n"],
    ["fence text inside a code block", "```\n:::interactive{name=\"fake-stage\"}\n:::\n```\n"],
    ["an empty body", ""],
  ])("finds nothing for %s", (_, body) => {
    expect(leadingInteractive(body)).toBeNull();
  });
});
