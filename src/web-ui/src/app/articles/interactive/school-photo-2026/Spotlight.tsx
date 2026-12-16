import { useId, useLayoutEffect, useRef, type KeyboardEvent, type MouseEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { Medal, Tile } from "./Figure";
import { stillSrc, type CastMember, type Competition, type Snapshot } from "./snapshot";
import styles from "./SchoolPhoto2026.module.css";

export const HERO_TRANSITION = "school-photo-hero";

interface SpotlightProps {
  snapshot: Snapshot;
  member: CastMember;
  competition: Competition | undefined;
  position: number;
  total: number;
  onPrevious: () => void;
  onNext: () => void;
  onDismiss: () => void;
}

function formatDate(locale: string, iso: string, options: Intl.DateTimeFormatOptions) {
  return new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }).format(new Date(iso));
}

function hostOf(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

// One project brought downstage under a follow-spot. A modal dialog, so the
// rest of the page is inert and Tab stays inside while it is open.
export function Spotlight({
  snapshot,
  member,
  competition,
  position,
  total,
  onPrevious,
  onNext,
  onDismiss,
}: SpotlightProps) {
  const t = useTranslations("year-in-review.schoolPhoto");
  const locale = useLocale();
  const ref = useRef<HTMLDialogElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();

  // Layout effect so the dialog is open inside the same synchronous update a
  // view transition captures.
  useLayoutEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    // showModal focuses the first link, where a stray Enter would navigate
    // away; the close button is the safe place to start.
    closeRef.current?.focus();
  }, []);

  const onKeyDown = (event: KeyboardEvent<HTMLDialogElement>) => {
    if (event.key === "Escape") {
      // Handled here rather than via `cancel`, which Chrome stops letting
      // pages cancel after a repeat without fresh user activation.
      event.preventDefault();
      onDismiss();
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      onNext();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      onPrevious();
    }
  };

  const onClick = (event: MouseEvent<HTMLDialogElement>) => {
    const target = event.target as HTMLElement;
    if (target === event.currentTarget || target.dataset.dismiss !== undefined) onDismiss();
  };

  return (
    <dialog
      ref={ref}
      className={styles.spotlight}
      aria-labelledby={titleId}
      data-winner={competition ? "" : undefined}
      onKeyDown={onKeyDown}
      onClick={onClick}
      onClose={onDismiss}
    >
      <div className={styles.spotLayout} data-dismiss>
        <div className={styles.cone} aria-hidden="true" />
        <div className={styles.hero} data-dismiss key={`hero-${member.slug}`}>
          <span className={styles.heroFigure} style={{ viewTransitionName: HERO_TRANSITION }}>
            <Tile snapshot={snapshot} member={member} size={320} />
            {competition && (
              <Medal
                snapshot={snapshot}
                competition={competition}
                size={320}
                className={styles.heroMedal}
              />
            )}
            <span className={styles.legs} aria-hidden="true">
              <span />
              <span />
            </span>
          </span>
        </div>

        <div className={styles.copy} key={member.slug}>
          {competition && (
            <p className={styles.honour}>
              <span className={styles.honourTitle}>
                {t("winnerOf", { competition: competition.name })}
              </span>
              <span className={styles.honourDetail}>
                {t("decided", {
                  entries: competition.entries,
                  month: formatDate(locale, competition.decidedOn, {
                    month: "long",
                    year: "numeric",
                  }),
                })}
              </span>
            </p>
          )}
          <h2 id={titleId} className={styles.spotTitle}>
            {member.title}
          </h2>
          {member.tagline && <p className={styles.tagline}>{member.tagline}</p>}

          <dl className={styles.facts}>
            {member.makers.length > 0 && (
              <div>
                <dt>{t("madeBy")}</dt>
                <dd>{member.makers.join(", ")}</dd>
              </div>
            )}
            {member.tippedOffBy && (
              <div>
                <dt>{t("tippedOffBy")}</dt>
                <dd>{member.tippedOffBy}</dd>
              </div>
            )}
            <div>
              <dt>{t("posted")}</dt>
              <dd>
                {formatDate(locale, member.posted, {
                  day: "numeric",
                  month: "long",
                  year: "numeric",
                })}
              </dd>
            </div>
            {member.tags.length > 0 && (
              <div>
                <dt>{t("tags")}</dt>
                <dd>{member.tags.join(", ")}</dd>
              </div>
            )}
          </dl>

          {member.still && (
            // eslint-disable-next-line @next/next/no-img-element -- pre-sized static webp
            <img
              className={styles.still}
              src={stillSrc(snapshot, member.slug)}
              alt={t("screenshot", { title: member.title })}
              width={384}
              height={216}
              decoding="async"
            />
          )}

          <p className={styles.links}>
            <Link className={styles.primaryLink} href={`/projects/${member.slug}`}>
              {t("projectPage")}
            </Link>
            {member.url && (
              <a className={styles.secondaryLink} href={member.url} target="_blank" rel="noopener noreferrer">
                {t("visit", { host: hostOf(member.url) })}
              </a>
            )}
            {competition && (
              <Link className={styles.secondaryLink} href={`/competitions/${competition.slug}`}>
                {t("competitionPage", { competition: competition.name })}
              </Link>
            )}
          </p>
        </div>
      </div>

      <div className={styles.controls}>
        <button type="button" className={styles.step} onClick={onPrevious}>
          <span aria-hidden="true">‹</span> {t("previous")}
        </button>
        <span className={styles.position}>{t("castPosition", { position, total })}</span>
        <button type="button" className={styles.step} onClick={onNext}>
          {t("next")} <span aria-hidden="true">›</span>
        </button>
      </div>
      <button type="button" className={styles.close} onClick={onDismiss} ref={closeRef}>
        <span aria-hidden="true">×</span>
        <span className={styles.visuallyHidden}>{t("close")}</span>
      </button>
    </dialog>
  );
}
