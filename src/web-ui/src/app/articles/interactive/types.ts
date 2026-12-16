import type { ComponentType, ReactNode } from "react";

// What every interactive block receives. `fallback` is the markdown the author
// wrote inside the `:::interactive` container, already rendered: the same
// content the email shows, and what the block shows while its code loads.
// For a block that opens the article with nothing inside it, the fallback is
// the article's cover.
export interface InteractiveBlockProps {
  fallback: ReactNode;
}

// How the article's title band dresses when this block opens the article, so
// the header reads as part of the block's world rather than the site's.
// Colours are CSS colour values.
export interface LeadTheme {
  // Where the block's bottom edge meets the band; the band fades from it.
  edge: string;
  ground: string;
  ink: string;
  muted: string;
  accent: string;
  // A CSS font-family for the title. A face the block loads itself arrives
  // with the block, so the title shows the fallback until then.
  displayFont: string;
}

export interface InteractiveBlock {
  component: ComponentType<InteractiveBlockProps>;
  lead?: LeadTheme;
}
