"use client";

import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";
import { flushSync } from "react-dom";
import { useTranslations } from "next-intl";
import type { InteractiveBlockProps } from "../types";
import { Figure } from "./Figure";
import { fraunces } from "./fonts";
import {
  castOrder,
  landscapeStaging,
  portraitStaging,
  type Staging,
} from "./staging";
import { SNAPSHOT, type Snapshot } from "./snapshot";
import { HERO_TRANSITION, Spotlight } from "./Spotlight";
import styles from "./SchoolPhoto2026.module.css";

// Below this container width the portrait staging is used. Must match the
// @container queries in SchoolPhoto2026.module.css.
export const PORTRAIT_BELOW = 900;

// A slower, weightier morph than the 250ms default: stepping forward, not a
// cross-fade.
const STEP_TIMING = `::view-transition-group(${HERO_TRANSITION}){animation-duration:560ms;animation-timing-function:cubic-bezier(.3,0,.2,1)}`;

type ViewTransitionDocument = Document & {
  startViewTransition?: (update: () => void) => { finished: Promise<void> };
};

function prefersReducedMotion() {
  return (
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

// The figure "steps forward": its tile on the riser and the large one in the
// spotlight share a view-transition name for the one frame either side of the
// change, so the browser morphs one into the other. Without view transitions
// (or with reduced motion) the change is simply applied. `after` runs once
// the change is in the DOM: focus cannot move to the stage while the modal
// spotlight is still open over it.
function stepAcross(
  update: () => void,
  stageTile: HTMLElement | null,
  into: boolean,
  after?: () => void,
) {
  const doc = document as ViewTransitionDocument;
  if (!doc.startViewTransition || !stageTile || prefersReducedMotion()) {
    flushSync(update);
    after?.();
    return;
  }
  if (into) stageTile.style.viewTransitionName = HERO_TRANSITION;
  const transition = doc.startViewTransition(() => {
    stageTile.style.viewTransitionName = into ? "" : HERO_TRANSITION;
    flushSync(update);
    after?.();
  });
  transition.finished.finally(() => {
    stageTile.style.viewTransitionName = "";
  });
}

function neighbourInRow(staging: Staging, from: number, direction: -1 | 1) {
  const row = staging.rows.findIndex((r) => r.includes(from));
  const target = staging.rows[row + direction];
  if (!target) return from;
  const x = staging.placements[from].x;
  return target.reduce((best, i) =>
    Math.abs(staging.placements[i].x - x) < Math.abs(staging.placements[best].x - x) ? i : best,
  );
}

export function SchoolPhoto({ snapshot }: { snapshot: Snapshot }) {
  const t = useTranslations("year-in-review.schoolPhoto");
  const hintId = useId();
  const cast = useMemo(() => castOrder(snapshot), [snapshot]);
  const landscape = useMemo(() => landscapeStaging(cast), [cast]);
  const portrait = useMemo(() => portraitStaging(cast), [cast]);
  const competitions = useMemo(
    () => new Map(snapshot.competitions.map((c) => [c.slug, c])),
    [snapshot],
  );

  const rootRef = useRef<HTMLElement>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const [curtain, setCurtain] = useState<"closed" | "open">("closed");
  const [selected, setSelected] = useState<number | null>(null);
  const [rover, setRover] = useState(0);

  // Curtain up the first time the stage is properly in view.
  useEffect(() => {
    const root = rootRef.current;
    if (!root || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setCurtain("open");
          observer.disconnect();
        }
      },
      { threshold: 0.25 },
    );
    observer.observe(root);
    return () => observer.disconnect();
  }, []);

  const tileOf = (i: number) =>
    buttons.current[i]?.querySelector<HTMLElement>("[data-tile]") ?? null;

  const open = (i: number) => {
    setCurtain("open");
    stepAcross(() => setSelected(i), tileOf(i), true);
  };

  const dismiss = () => {
    if (selected === null) return;
    const at = selected;
    stepAcross(
      () => {
        setSelected(null);
        setRover(at);
      },
      tileOf(at),
      false,
      () => buttons.current[at]?.focus({ preventScroll: true }),
    );
  };

  const step = (by: number) =>
    setSelected((i) => (i === null ? i : (i + by + cast.length) % cast.length));

  const moveFocus = (to: number) => {
    setRover(to);
    buttons.current[to]?.focus();
  };

  const onFigureKey = (i: number) => (event: KeyboardEvent<HTMLButtonElement>) => {
    const staging =
      (rootRef.current?.clientWidth ?? Infinity) < PORTRAIT_BELOW ? portrait : landscape;
    const moves: Record<string, () => number> = {
      ArrowLeft: () => Math.max(0, i - 1),
      ArrowRight: () => Math.min(cast.length - 1, i + 1),
      ArrowUp: () => neighbourInRow(staging, i, -1),
      ArrowDown: () => neighbourInRow(staging, i, 1),
      Home: () => 0,
      End: () => cast.length - 1,
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    moveFocus(move());
  };

  const member = selected === null ? null : cast[selected];
  const rootVars = {
    "--l-floor": landscape.floorTop,
    "--l-floor-z": landscape.floorZ,
    "--p-floor": portrait.floorTop,
    "--p-floor-z": portrait.floorZ,
    "--p-height": portrait.height,
  } as CSSProperties;

  return (
    <section
      ref={rootRef}
      className={`${styles.root} ${fraunces.variable}`}
      style={rootVars}
      data-curtain={curtain}
      aria-labelledby={`${hintId}-title`}
    >
      {/* A CSS module cannot hold this selector: it names no local class. */}
      <style href="school-photo-2026-step" precedence="default">
        {STEP_TIMING}
      </style>
      <div className={styles.proscenium}>
        <div className={styles.backdrop} aria-hidden="true" />
        <div className={styles.floor} aria-hidden="true" />
        {(["landscape", "portrait"] as const).map((format) =>
          (format === "landscape" ? landscape : portrait).risers.map((riser, r) => (
            <div
              key={`${format}-${r}`}
              className={styles.riser}
              data-format={format}
              aria-hidden="true"
              style={
                {
                  "--rx": riser.left,
                  "--ry": riser.top,
                  "--rw": riser.width,
                  "--rh": riser.height,
                  zIndex: riser.z,
                } as CSSProperties
              }
            />
          )),
        )}

        <header className={styles.banner}>
          <h2 id={`${hintId}-title`} className={styles.wordmark}>
            naglasúpan {snapshot.year}
          </h2>
          <p className={styles.summary}>
            {t("summary", {
              projects: snapshot.projects.length,
              competitions: snapshot.competitions.length,
            })}
          </p>
        </header>

        <ul className={styles.cast} aria-describedby={hintId}>
          {cast.map((p, i) => (
            <Figure
              key={p.slug}
              snapshot={snapshot}
              member={p}
              competition={p.won ? competitions.get(p.won) : undefined}
              landscape={landscape.placements[i]}
              portrait={portrait.placements[i]}
              tabbable={i === rover}
              buttonRef={(el) => {
                buttons.current[i] = el;
              }}
              onSelect={() => open(i)}
              onFocus={() => setRover(i)}
              onKeyDown={onFigureKey(i)}
            />
          ))}
        </ul>
        <p id={hintId} className={styles.visuallyHidden}>
          {t("keyboardHint")}
        </p>

        <div className={styles.houseLights} aria-hidden="true" />
        <div className={`${styles.drape} ${styles.drapeLeft}`} aria-hidden="true" />
        <div className={`${styles.drape} ${styles.drapeRight}`} aria-hidden="true" />
        <div className={styles.fringe} aria-hidden="true" />
        <div className={styles.valance} aria-hidden="true" />
      </div>

      {member && selected !== null && (
        <Spotlight
          snapshot={snapshot}
          member={member}
          competition={member.won ? competitions.get(member.won) : undefined}
          position={selected + 1}
          total={cast.length}
          onPrevious={() => step(-1)}
          onNext={() => step(1)}
          onDismiss={dismiss}
        />
      )}
    </section>
  );
}

export default function SchoolPhoto2026({ fallback }: InteractiveBlockProps) {
  // The scene is server-rendered, but without scripts its figures are buttons
  // that do nothing; those readers get the author's static picture instead.
  return (
    <>
      <SchoolPhoto snapshot={SNAPSHOT} />
      <div className={styles.withoutScripts}>{fallback}</div>
    </>
  );
}
