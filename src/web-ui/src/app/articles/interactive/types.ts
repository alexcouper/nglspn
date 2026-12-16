import type { ReactNode } from "react";

// What every interactive block receives. `fallback` is the markdown the author
// wrote inside the `:::interactive` container, already rendered: the same
// content the email shows, and what the block shows while its code loads.
export interface InteractiveBlockProps {
  fallback: ReactNode;
}
