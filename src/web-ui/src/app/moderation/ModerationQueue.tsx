"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import type {
  ModerationQueue as QueueName,
  ModerationQueuePage,
  ModerationRow,
  RejectInput,
  TrustLevel,
} from "@/lib/api";
import { useToasts } from "@/contexts/toasts";
import { useRequireModerator } from "@/hooks/useRequireModerator";
import { ModerationHeader } from "./ModerationNav";
import { ModerationRowCard } from "./ModerationRowCard";
import { useModerationActions } from "./useModerationActions";

const QUEUES: readonly QueueName[] = ["flagged", "recent", "resolved"];

export function ModerationQueue() {
  const { isReady } = useRequireModerator();
  const t = useTranslations("moderation.queue");
  const { showToast } = useToasts();
  const actions = useModerationActions();
  const [queue, setQueue] = useState<QueueName>("flagged");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<ModerationQueuePage | null>(null);

  useEffect(() => {
    if (!isReady) return;
    let cancelled = false;
    api.moderation
      .listQueue(queue, page)
      .then((loaded) => {
        if (!cancelled) setResult(loaded);
      })
      .catch(() => {
        if (cancelled) return;
        setResult(null);
        showToast({ kind: "error", title: t("loadFailed") });
      });
    return () => {
      cancelled = true;
    };
  }, [isReady, queue, page, showToast, t]);

  // A decided item leaves an open tab; in Resolved it stays, showing the new
  // decision.
  const applyDecision = useCallback(
    (decided: ModerationRow) => {
      setResult((current) => {
        if (!current) return current;
        const rows =
          queue === "resolved"
            ? current.rows.map((r) => (r.id === decided.id ? decided : r))
            : current.rows.filter((r) => r.id !== decided.id);
        return { ...current, rows, total: current.total - (current.rows.length - rows.length) };
      });
    },
    [queue],
  );

  const accept = async (row: ModerationRow) => {
    const decided = await actions.accept(row);
    if (decided) applyDecision(decided);
    return decided;
  };

  const reject = async (row: ModerationRow, input: RejectInput) => {
    const decided = await actions.reject(row, input);
    if (decided) {
      applyDecision(decided);
      if (decided.author) updateAuthorTrust(decided.author.id, decided.author.trust_level);
    }
    return decided;
  };

  const updateAuthorTrust = (authorId: string, level: TrustLevel) => {
    setResult((current) =>
      current && {
        ...current,
        rows: current.rows.map((r) =>
          r.author?.id === authorId
            ? { ...r, author: { ...r.author, trust_level: level } }
            : r,
        ),
      },
    );
  };

  const changeTrust = async (authorId: string, name: string, level: TrustLevel) => {
    const user = await actions.setTrustLevel(authorId, name, level);
    if (user) updateAuthorTrust(user.id, user.trust_level);
  };

  if (!isReady) return null;

  const switchTo = (next: QueueName) => {
    if (next === queue) return;
    setResult(null);
    setPage(1);
    setQueue(next);
  };

  return (
    <>
      <ModerationHeader title={t("title")} subtitle={t("subtitle")} />
      <section className="py-8 px-4 sm:px-6">
        <div className="max-w-3xl mx-auto space-y-4">
          <div
            role="tablist"
            aria-label={t("tabsLabel")}
            className="flex gap-1 border-b border-border"
          >
            {QUEUES.map((name) => (
              <button
                key={name}
                type="button"
                role="tab"
                aria-selected={queue === name}
                onClick={() => switchTo(name)}
                className={`-mb-px border-b-2 px-3 py-2 text-sm transition-colors ${
                  queue === name
                    ? "border-accent font-medium text-foreground"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                {t(`tabs.${name}`)}
              </button>
            ))}
          </div>
          <p className="text-sm text-muted-foreground">{t(`tabHints.${queue}`)}</p>

          {result === null ? (
            <div className="space-y-3" aria-hidden>
              {[0, 1, 2].map((i) => (
                <div key={i} className="skeleton rounded-xl h-32" />
              ))}
            </div>
          ) : result.rows.length === 0 ? (
            <div className="bg-white rounded-xl border border-border px-6 py-16 text-center">
              <p className="text-sm text-muted-foreground">{t(`empty.${queue}`)}</p>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-border divide-y divide-slate-100 overflow-hidden">
              {result.rows.map((row) => (
                <ModerationRowCard
                  key={`${row.type}:${row.id}:${row.item?.id ?? ""}`}
                  row={row}
                  onAccept={accept}
                  onReject={reject}
                  onTrustChange={changeTrust}
                />
              ))}
            </div>
          )}

          {result && result.pages > 1 && (
            <div className="flex items-center justify-between gap-2 text-sm">
              <button
                type="button"
                className="btn-secondary !px-3 !py-1.5"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                {t("previous")}
              </button>
              <span className="text-muted-foreground">
                {t("pageOf", { page, pages: result.pages })}
              </span>
              <button
                type="button"
                className="btn-secondary !px-3 !py-1.5"
                disabled={page >= result.pages}
                onClick={() => setPage(page + 1)}
              >
                {t("next")}
              </button>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
