import { INTERACTIVE_BLOCKS } from "./registry";
import type { InteractiveBlock } from "./types";

/** The registered block called `name`, if there is one. */
export function interactiveBlock(name: string): InteractiveBlock | undefined {
  // Own keys only: `constructor` is a valid slug, and a plain lookup would
  // find Object's.
  return Object.hasOwn(INTERACTIVE_BLOCKS, name)
    ? INTERACTIVE_BLOCKS[name]
    : undefined;
}
