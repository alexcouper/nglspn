import raw from "./snapshot.json";

// Frozen at the end of 2026 from the production API. A year in review describes
// the year as it was: a project renamed or deleted later stays as it stood.
export interface Competition {
  slug: string;
  name: string;
  decidedOn: string;
  entries: number;
}

export interface CastMember {
  slug: string;
  title: string;
  tagline: string | null;
  posted: string;
  url: string | null;
  tags: string[];
  makers: string[];
  tippedOffBy: string | null;
  icon: boolean;
  still: boolean;
  won: string | null;
}

export interface Snapshot {
  year: number;
  assetBase: string;
  competitions: Competition[];
  projects: CastMember[];
}

export const SNAPSHOT: Snapshot = raw;

export function iconSrc(snapshot: Snapshot, slug: string, size: 128 | 320) {
  return `${snapshot.assetBase}/icons/${slug}-${size}.webp`;
}

export function trophySrc(snapshot: Snapshot, competition: string, size: 128 | 320) {
  return `${snapshot.assetBase}/trophies/${competition}-${size}.webp`;
}

export function stillSrc(snapshot: Snapshot, slug: string) {
  return `${snapshot.assetBase}/stills/${slug}.webp`;
}
