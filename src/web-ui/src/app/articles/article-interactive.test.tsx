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
import { remarkGallery } from "./remark-gallery";
import { articleSanitizeSchema } from "./sanitize-schema";

// A stand-in for the registry, so these tests do not depend on any real
// block. `fake-stage` shows its fallback inside a marked region, so a test can
// tell "the fallback was passed in" from "the fallback leaked around it".
vi.mock("./interactive/registry", () => ({
  INTERACTIVE_BLOCKS: {
    "fake-stage": function FakeStage({ fallback }: InteractiveBlockProps) {
      return (
        <section data-testid="fake-stage">
          <div data-testid="fake-stage-fallback">{fallback}</div>
        </section>
      );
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

function anArticle(body: string): Article {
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
  } as unknown as Article;
}

function aProject(): Project {
  return { id: "p-1", slug: "p", title: "P", images: [] } as unknown as Project;
}

// ------------------------------------------------------------------ mounting

async function mountArticleBody(body: string) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  let root!: Root;
  await act(async () => {
    root = createRoot(container);
    root.render(
      <ArticleRenderContent
        container={projectContainer(aProject())}
        article={anArticle(body)}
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
  return { body: container.querySelector(".markdown-article")!, unmount };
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

// ------------------------------------------------------------------ asserts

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
    const { body, unmount } = await mountArticleBody(
      `:::interactive[Stage label]{name="fake-stage"}\n${STAGE_PHOTO}\n:::\n`,
    );

    expect(fakeStage(body)).not.toBeNull();
    expect(body.textContent).not.toContain("Stage label");

    unmount();
  });

  it("still handles directives nested in the fallback", async () => {
    const { body, unmount } = await mountArticleBody(
      '::::interactive{name="fake-stage"}\n:::gallery\n![One](a.svg)\n\n![Two](b.svg)\n:::\n::::\n',
    );

    expect(fakeStage(body)?.querySelector(".article-gallery")).not.toBeNull();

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
