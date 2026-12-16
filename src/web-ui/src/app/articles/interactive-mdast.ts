import type { Node } from "mdast";
import type { ContainerDirective } from "mdast-util-directive";

// An interactive block is a container directive naming a component in
// `interactive/registry.ts`, holding ordinary markdown as its fallback:
//
//     :::interactive{name="school-photo-2026"}
//     ![88 projects on stage](https://…/photo.jpg)
//     :::
//
// The fallback is what the email and a reader without the block's code see,
// so it stays real markdown rather than an attribute.
export const INTERACTIVE_DIRECTIVE_NAME = "interactive";

// The attribute `remark-gallery` puts on the wrapper it builds, as a hast
// property name; it reaches the DOM as `data-interactive`. Not `name`:
// hast-util-sanitize clobbers that one with a `user-content-` prefix.
export const INTERACTIVE_PROPERTY = "dataInteractive";

// Lowercase words joined by single hyphens, at most 64 characters. The name
// ends up as a registry key and an attribute value, so nothing outside this
// shape is let through — here, and again by the sanitiser.
export const INTERACTIVE_NAME = /^(?=.{1,64}$)[a-z0-9]+(?:-[a-z0-9]+)*$/;

export function isInteractiveDirective(node: Node): node is ContainerDirective {
  return (
    node.type === "containerDirective" &&
    (node as ContainerDirective).name === INTERACTIVE_DIRECTIVE_NAME
  );
}

export function isInteractiveName(value: unknown): value is string {
  return typeof value === "string" && INTERACTIVE_NAME.test(value);
}

/** The block's `name`, or null if it is missing or not a slug. */
export function interactiveNameFromMdast(
  node: ContainerDirective,
): string | null {
  const name = node.attributes?.name;
  return isInteractiveName(name) ? name : null;
}
