"use client";

import { useState } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ModerationRow, RejectInput, TrustLevel } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import { DecisionHistory } from "./DecisionHistory";
import { RejectDialog } from "./RejectDialog";
import {
  acceptIsNoOp,
  isEditedSinceReview,
  opensOnFullText,
  rejectIsNoOp,
  viewHref,
} from "./row-rules";
import { TrustLevelSelect, trustBadgeClass } from "./TrustLevelSelect";

const REASONS = [
  "distrusted_author",
  "new_content",
  "external_source",
  "project_review",
  "moderator_action",
] as const;

function isKnownReason(reason: string): reason is (typeof REASONS)[number] {
  return (REASONS as readonly string[]).includes(reason);
}

interface Props {
  row: ModerationRow;
  onAccept: (row: ModerationRow) => Promise<unknown>;
  // Resolves to null when the rejection failed; the dialog then stays open.
  onReject: (
    row: ModerationRow,
    input: RejectInput,
  ) => Promise<ModerationRow | null>;
  onTrustChange: (
    authorId: string,
    name: string,
    level: TrustLevel,
  ) => Promise<unknown>;
  // The content view lets a row unfold its decision history.
  withHistory?: boolean;
}

// One subject with what a moderator needs to judge it, and the decision
// buttons. The queue and the content view both list these.
export function ModerationRowCard({
  row,
  onAccept,
  onReject,
  onTrustChange,
  withHistory = false,
}: Props) {
  const t = useTranslations("moderation.row");
  const tTrust = useTranslations("moderation.trust");
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [authorOpen, setAuthorOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [fullTextOpen, setFullTextOpen] = useState(() => opensOnFullText(row));

  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await work();
    } finally {
      setBusy(false);
    }
  };

  const author = row.author;
  const authorName = author?.name || t("unnamedAuthor");
  const decision = row.last_decision;
  const edited = isEditedSinceReview(row);
  const hasMoreText = Boolean(row.body && row.body.trim() !== row.excerpt);
  const href = viewHref(row);

  return (
    <article
      className="bg-white rounded-xl border border-border px-4 py-4 space-y-3" aria-label={row.title}>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="badge badge-neutral">{t(`type.${row.type}`)}</span>
        {row.is_live ? (
          <span className="badge badge-success">{t("live")}</span>
        ) : (
          <span className="badge badge-warning">{t("hidden")}</span>
        )}
        {row.item && row.item.status === "open" && (
          <span className="badge badge-accent">
            {isKnownReason(row.item.reason)
              ? t(`reason.${row.item.reason}`)
              : row.item.reason}
          </span>
        )}
        {edited && <span className="badge badge-accent">{t("editedSinceReview")}</span>}
      </div>

      <div className="min-w-0">
        <h3 className="text-base font-medium text-foreground break-words">
          {row.title}
        </h3>
        {fullTextOpen && row.body && row.body.trim() !== row.title ? (
          <p className="text-sm text-foreground mt-1 break-words whitespace-pre-wrap">
            {row.body}
          </p>
        ) : (
          row.excerpt &&
          row.excerpt !== row.title && (
            <p className="text-sm text-muted-foreground mt-1 break-words">
              {row.excerpt}
            </p>
          )
        )}
        {hasMoreText && (
          <button
            type="button"
            onClick={() => setFullTextOpen((open) => !open)}
            aria-expanded={fullTextOpen}
            className="text-xs font-medium text-accent hover:underline mt-1"
          >
            {fullTextOpen ? t("showLess") : t("showFullText")}
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        {author ? (
          <>
            <span>{t("byAuthor")}</span>
            <button
              type="button"
              onClick={() => setAuthorOpen((open) => !open)}
              aria-expanded={authorOpen}
              className="font-medium text-foreground underline decoration-dotted underline-offset-2 hover:text-accent"
            >
              {authorName}
            </button>
            <span className={trustBadgeClass(author.trust_level)}>
              {tTrust(`levels.${author.trust_level}`)}
            </span>
            <span>{t("joined", { date: formatDate(author.joined_at) })}</span>
          </>
        ) : (
          <span>{t("noAuthor")}</span>
        )}
        <span>{t("editedAt", { date: formatDate(row.content_edited_at) })}</span>
      </div>

      {author && authorOpen && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted px-3 py-2">
          <span className="text-xs font-medium text-foreground">
            {tTrust("label")}
          </span>
          <TrustLevelSelect
            label={t("authorPanelLabel", { name: authorName })}
            value={author.trust_level}
            disabled={busy}
            onChange={(level) =>
              run(() => onTrustChange(author.id, authorName, level))
            }
          />
        </div>
      )}

      <p className="text-xs text-muted-foreground">
        {decision
          ? t("lastDecision", {
              status: decision.status,
              name: decision.resolved_by_name || t("someone"),
              date: decision.resolved_at ? formatDate(decision.resolved_at) : "",
            })
          : t("neverReviewed")}
        {decision?.note ? ` · ${decision.note}` : ""}
      </p>

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn-primary !px-4 !py-1.5"
          disabled={busy || acceptIsNoOp(row)}
          onClick={() => run(() => onAccept(row))}
        >
          {t("accept")}
        </button>
        <button
          type="button"
          className="btn-secondary !px-4 !py-1.5"
          disabled={busy || rejectIsNoOp(row)}
          onClick={() => setRejecting(true)}
        >
          {t("reject")}
        </button>
        {withHistory && (
          <button
            type="button"
            className="btn-ghost !px-3 !py-1.5"
            onClick={() => setHistoryOpen((open) => !open)}
            aria-expanded={historyOpen}
          >
            {historyOpen ? t("hideHistory") : t("showHistory")}
          </button>
        )}
        {href && (
          <Link
            href={href}
            className="btn-ghost !px-3 !py-1.5 ml-auto"
            target="_blank"
            rel="noopener"
          >
            {href === row.link ? t("view") : t("preview")}
          </Link>
        )}
      </div>

      {withHistory && historyOpen && (
        <DecisionHistory
          row={row}
          version={decision?.resolved_at ?? ""}
        />
      )}

      {rejecting && (
        <RejectDialog
          isOpen
          subjectTitle={row.title}
          canDistrust={Boolean(author)}
          busy={busy}
          onCancel={() => setRejecting(false)}
          onConfirm={(input) =>
            run(async () => {
              if (await onReject(row, input)) setRejecting(false);
            })
          }
        />
      )}
    </article>
  );
}
