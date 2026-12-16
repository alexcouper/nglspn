import type { CSSProperties, KeyboardEvent, Ref } from "react";
import { useTranslations } from "next-intl";
import { textTile, tileColour, tilt, type Placement } from "./staging";
import { iconSrc, trophySrc, type CastMember, type Competition, type Snapshot } from "./snapshot";
import styles from "./SchoolPhoto2026.module.css";

// The app-icon face of a project: its icon on white, or its name on a colour
// card when it has none. Used on the risers and, larger, in the spotlight.
export function Tile({
  snapshot,
  member,
  size,
  className,
}: {
  snapshot: Snapshot;
  member: CastMember;
  size: 128 | 320;
  className?: string;
}) {
  const style = { "--tilt": `${tilt(member.slug)}deg` } as CSSProperties;
  if (member.icon) {
    return (
      <span className={`${styles.tile} ${className ?? ""}`} style={style} data-tile>
        {/* eslint-disable-next-line @next/next/no-img-element -- pre-sized static webp; nothing for the optimiser to do */}
        <img src={iconSrc(snapshot, member.slug, size)} alt="" loading="lazy" decoding="async" />
      </span>
    );
  }
  const { text, scale } = textTile(member.title);
  return (
    <span
      className={`${styles.tile} ${styles.textTile} ${className ?? ""}`}
      style={{ ...style, background: tileColour(member.slug), "--k": scale } as CSSProperties}
      data-tile
    >
      {text}
    </span>
  );
}

export function Medal({
  snapshot,
  competition,
  size,
  className,
}: {
  snapshot: Snapshot;
  competition: Competition;
  size: 128 | 320;
  className?: string;
}) {
  return (
    <span className={`${styles.medal} ${className ?? ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element -- pre-sized static webp */}
      <img src={trophySrc(snapshot, competition.slug, size)} alt="" loading="lazy" decoding="async" />
    </span>
  );
}

interface FigureProps {
  snapshot: Snapshot;
  member: CastMember;
  competition: Competition | undefined;
  landscape: Placement;
  portrait: Placement;
  tabbable: boolean;
  buttonRef: Ref<HTMLButtonElement>;
  onSelect: () => void;
  onFocus: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => void;
}

export function Figure({
  snapshot,
  member,
  competition,
  landscape,
  portrait,
  tabbable,
  buttonRef,
  onSelect,
  onFocus,
  onKeyDown,
}: FigureProps) {
  const t = useTranslations("year-in-review.schoolPhoto");
  const place = {
    "--lx": landscape.x,
    "--lf": landscape.feet,
    "--ls": landscape.size,
    "--lz": landscape.z,
    "--px": portrait.x,
    "--pf": portrait.feet,
    "--ps": portrait.size,
    "--pz": portrait.z,
  } as CSSProperties;
  return (
    <li className={styles.figure} style={place} data-winner={competition ? "" : undefined}>
      <button
        ref={buttonRef}
        type="button"
        className={styles.figureButton}
        tabIndex={tabbable ? 0 : -1}
        aria-label={
          competition
            ? t("winnerFigure", { title: member.title, competition: competition.name })
            : member.title
        }
        data-slug={member.slug}
        onClick={onSelect}
        onFocus={onFocus}
        onKeyDown={onKeyDown}
      >
        <Tile snapshot={snapshot} member={member} size={128} />
        {competition && <Medal snapshot={snapshot} competition={competition} size={128} />}
        <span className={styles.legs} aria-hidden="true">
          <span />
          <span />
        </span>
        {competition && (
          <span className={styles.billing} aria-hidden="true">
            {competition.name}
          </span>
        )}
      </button>
    </li>
  );
}
