import type { Element } from "hast";
import { INTERACTIVE_PROPERTY, isInteractiveName } from "./interactive-mdast";

/**
 * The block name on a rendered `<div data-interactive>`, or null if the
 * element is an ordinary div.
 *
 * Read off the hast node after sanitisation, like `galleryImagesFromElement`,
 * so only a name the allowlist kept is ever looked up.
 */
export function interactiveNameFromElement(
  element: Element | undefined,
): string | null {
  const name = element?.properties?.[INTERACTIVE_PROPERTY];
  return isInteractiveName(name) ? name : null;
}
