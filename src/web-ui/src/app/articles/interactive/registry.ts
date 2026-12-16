import { lazy, type ComponentType } from "react";
import type { InteractiveBlockProps } from "./types";

// The interactive blocks an article body may name with
// `:::interactive{name="..."}`. A block exists once its component is merged
// here; a name that is not in this map renders its fallback content only.
// Each entry is loaded on demand so no article page pays for a block it does
// not contain. `lazy` rather than `next/dynamic`: the mount point supplies the
// Suspense boundary, which is how the block's fallback shows while it loads.
export const INTERACTIVE_BLOCKS: Record<
  string,
  ComponentType<InteractiveBlockProps>
> = {
  "school-photo-2026": lazy(
    () => import("./school-photo-2026/SchoolPhoto2026"),
  ),
};
