import { lazy } from "react";
import { schoolPhoto2026Lead } from "./school-photo-2026/lead";
import type { InteractiveBlock } from "./types";

// The interactive blocks an article body may name with
// `:::interactive{name="..."}`. A block exists once its component is merged
// here; a name that is not in this map renders its fallback content only.
// Each component is loaded on demand so no article page pays for a block it
// does not contain. `lazy` rather than `next/dynamic`: the mount point
// supplies the Suspense boundary, which is how the block's fallback shows
// while it loads. A `lead` theme is plain data and stays in the page bundle,
// because the header it dresses renders before the block arrives.
export const INTERACTIVE_BLOCKS: Record<string, InteractiveBlock> = {
  "school-photo-2026": {
    component: lazy(() => import("./school-photo-2026/SchoolPhoto2026")),
    lead: schoolPhoto2026Lead,
  },
};
