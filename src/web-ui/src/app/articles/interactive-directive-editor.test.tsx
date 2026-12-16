import { describe, expect, it } from "vitest";
import { act, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import {
  MDXEditor,
  directivesPlugin,
  imagePlugin,
  type MDXEditorMethods,
} from "@mdxeditor/editor";
import { remark } from "remark";
import remarkDirective from "remark-directive";
import type { ContainerDirective } from "mdast-util-directive";
import {
  galleryDirectiveDescriptor,
  passthroughDirectiveDescriptor,
} from "./GalleryDirectiveDescriptor";
import { interactiveDirectiveDescriptor } from "./InteractiveDirectiveDescriptor";

// ------------------------------------------------------------------ mounting

// A real MDXEditor with the directive descriptors in the order
// `ArticleEditor` registers them, so `getMarkdown()` is what a save sends.
async function mountEditor(markdown: string) {
  const ref = createRef<MDXEditorMethods>();
  const container = document.createElement("div");
  document.body.appendChild(container);
  let root!: Root;
  await act(async () => {
    root = createRoot(container);
    root.render(
      <MDXEditor
        ref={ref}
        markdown={markdown}
        plugins={[
          imagePlugin(),
          directivesPlugin({
            directiveDescriptors: [
              galleryDirectiveDescriptor,
              interactiveDirectiveDescriptor,
              passthroughDirectiveDescriptor,
            ],
            escapeUnknownTextDirectives: true,
          }),
        ]}
      />,
    );
  });
  return {
    container,
    saved: () => ref.current!.getMarkdown(),
    unmount: () => unmount(root, container),
  };
}

function unmount(root: Root, container: HTMLElement) {
  act(() => root.unmount());
  container.remove();
}

// ----------------------------------------------------------------- factories

function interactiveMarkdown(name: string, content: string): string {
  return `Before.\n\n:::interactive{name="${name}"}\n${content}\n:::\n\nAfter.\n`;
}

function aDirective(name: string): ContainerDirective {
  return { type: "containerDirective", name, attributes: {}, children: [] };
}

// ------------------------------------------------------------------ asserts

const parser = remark().use(remarkDirective);

// Compared as parsed trees without positions, so the editor's own
// whitespace choices do not count as a change but anything else does.
function expectSameDocument(actual: string, expected: string) {
  expect(withoutPositions(parser.parse(actual))).toEqual(
    withoutPositions(parser.parse(expected)),
  );
}

function withoutPositions(node: unknown): unknown {
  return JSON.parse(
    JSON.stringify(node, (key, value) => (key === "position" ? undefined : value)),
  );
}

// -------------------------------------------------------------------- tests

describe("the interactive directive descriptor", () => {
  it("claims :::interactive blocks and nothing else", () => {
    const claims = interactiveDirectiveDescriptor.testNode;

    expect(claims(aDirective("interactive"))).toBe(true);
    expect(claims(aDirective("gallery"))).toBe(false);
    expect(claims(aDirective("note"))).toBe(false);
  });
});

describe("an article with an interactive block in the editor", () => {
  const photo = "![88 projects on stage](https://cdn.example/stage.jpg)";

  it("saves the block back with its name and fallback intact", async () => {
    const markdown = interactiveMarkdown("school-photo-2026", photo);
    const editor = await mountEditor(markdown);

    expectSameDocument(editor.saved(), markdown);

    editor.unmount();
  });

  it("keeps a block whose name is not registered", async () => {
    const markdown = interactiveMarkdown("not-yet-merged", "Some *prose*.");
    const editor = await mountEditor(markdown);

    expectSameDocument(editor.saved(), markdown);

    editor.unmount();
  });

  it("shows a labelled placeholder naming the block", async () => {
    const editor = await mountEditor(
      interactiveMarkdown("school-photo-2026", photo),
    );
    const placeholder = editor.container.querySelector(
      '[data-testid="interactive-placeholder"]',
    );

    expect(placeholder?.textContent).toContain(
      "Interactive block: school-photo-2026",
    );

    editor.unmount();
  });

  it("leaves the fallback editable inside the placeholder", async () => {
    const editor = await mountEditor(
      interactiveMarkdown("school-photo-2026", "Fallback *prose*."),
    );
    const placeholder = editor.container.querySelector(
      '[data-testid="interactive-placeholder"]',
    )!;

    expect(placeholder.querySelector('[contenteditable="true"]')).not.toBeNull();
    expect(placeholder.textContent).toContain("Fallback prose.");

    editor.unmount();
  });
});
