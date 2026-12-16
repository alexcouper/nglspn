import { afterEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { Discussion } from "@/lib/api";
import { makeDiscussion, makeReply } from "@/test/factories";
import { DiscussionList } from "./DiscussionList";

let mounted: { root: Root; container: HTMLElement } | null = null;

async function mountList(discussions: Discussion[]) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  const noop = async () => {};
  await act(async () => {
    root.render(
      <DiscussionList
        discussions={discussions}
        currentUserId="me"
        onReply={noop}
        onEdit={noop}
        onDelete={noop}
      />,
    );
  });
  mounted = { root, container };
  return container;
}

afterEach(() => {
  if (mounted) {
    const { root, container } = mounted;
    act(() => root.unmount());
    container.remove();
    mounted = null;
  }
});

function commentText(container: HTMLElement, id: string): string {
  const comment = container.querySelector(`#comment-${id}`);
  if (!comment) throw new Error(`no comment ${id}`);
  return comment.textContent ?? "";
}

describe("DiscussionList moderation badge", () => {
  it("labels the author's own held discussion as waiting for review", async () => {
    const container = await mountList([
      makeDiscussion({ id: "held", moderation_state: "pending" }),
    ]);

    expect(commentText(container, "held")).toContain("Waiting for review");
  });

  it("labels a rejected discussion as not shown", async () => {
    const container = await mountList([
      makeDiscussion({ id: "gone", moderation_state: "rejected" }),
    ]);

    expect(commentText(container, "gone")).toContain("Not shown");
  });

  it("labels a held reply", async () => {
    const container = await mountList([
      makeDiscussion({
        replies: [makeReply({ id: "held-reply", moderation_state: "pending" })],
      }),
    ]);

    expect(commentText(container, "held-reply")).toContain("Waiting for review");
  });

  it("shows no label on a visible discussion", async () => {
    const container = await mountList([makeDiscussion({ id: "fine" })]);

    const text = commentText(container, "fine");
    expect(text).not.toContain("Waiting for review");
    expect(text).not.toContain("Not shown");
  });
});
