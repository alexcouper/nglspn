import remarkDirective from "remark-directive";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import { unified } from "unified";
import { interactiveBlock } from "./interactive/lookup";
import type { InteractiveBlock } from "./interactive/types";
import {
  interactiveNameFromMdast,
  isInteractiveDirective,
} from "./interactive-mdast";
import { isDirectiveLabel } from "./remark-gallery";

export interface LeadingInteractive {
  name: string;
  block: InteractiveBlock;
  // The markdown inside the block, without its fences or label.
  content: string;
  // The body after the block.
  rest: string;
}

// The read view's syntax, so "the first block" means what it renders as.
const parser = unified().use(remarkParse).use(remarkGfm).use(remarkDirective);

/**
 * The registered interactive block that opens `body`, if one does: it takes
 * the cover's place at the top of the article, and the rest of the body
 * renders below it. A block with a name that is not registered, or any block
 * after the first, is left to render where it stands.
 */
export function leadingInteractive(body: string): LeadingInteractive | null {
  const first = parser.parse(body).children[0];
  if (!first || !isInteractiveDirective(first)) return null;

  const name = interactiveNameFromMdast(first);
  const block = name === null ? undefined : interactiveBlock(name);
  const end = first.position?.end.offset;
  if (name === null || !block || end === undefined) return null;

  const inner = first.children.filter((child) => !isDirectiveLabel(child));
  const from = inner[0]?.position?.start.offset;
  const to = inner.at(-1)?.position?.end.offset;
  const content =
    from === undefined || to === undefined ? "" : body.slice(from, to);

  return { name, block, content, rest: body.slice(end) };
}
