import { Fraunces } from "next/font/google";

// Fraunces, as on the printed photo. Declared here rather than in the root
// layout so only a page that renders this block downloads it.
export const fraunces = Fraunces({
  subsets: ["latin"],
  style: ["normal", "italic"],
  axes: ["SOFT", "WONK", "opsz"],
  variable: "--font-fraunces",
  display: "swap",
});
