import type { LeadTheme } from "../types";

// The house and floor of the stage, its cream and brass: see `.root` in
// SchoolPhoto2026.module.css. The title face is Fraunces by the family name
// next/font gives `fonts.ts`, not through its variable class: importing
// fonts.ts here would put Fraunces on every article page, and the block's
// own chunk brings the face with it.
export const schoolPhoto2026Lead: LeadTheme = {
  edge: "#2a170c",
  ground: "#170a10",
  ink: "#f4e6c8",
  muted: "rgb(244 230 200 / 0.7)",
  accent: "#e6b450",
  displayFont: '"Fraunces", "Fraunces Fallback", Georgia, serif',
};
