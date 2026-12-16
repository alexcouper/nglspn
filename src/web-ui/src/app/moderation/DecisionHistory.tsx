"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import type { ModerationHistoryEntry, ModerationRow } from "@/lib/api";
import { formatDate } from "@/lib/utils";

// Every decision on one subject, newest first. Loaded when it is first shown;
// `version` changes when a decision is made, so the list picks it up.
export function DecisionHistory({
  row,
  version,
}: {
  row: ModerationRow;
  version: string;
}) {
  const t = useTranslations("moderation.history");
  const tRow = useTranslations("moderation.row");
  const [entries, setEntries] = useState<ModerationHistoryEntry[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.moderation
      .history(row.type, row.id)
      .then((loaded) => {
        if (!cancelled) setEntries(loaded);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [row.type, row.id, version]);

  if (failed) {
    return <p className="text-xs text-muted-foreground">{t("loadFailed")}</p>;
  }
  if (entries === null) {
    return <div className="skeleton rounded-lg h-10" aria-hidden />;
  }
  if (entries.length === 0) {
    return <p className="text-xs text-muted-foreground">{t("empty")}</p>;
  }
  return (
    <ol
      aria-label={t("label")}
      className="rounded-lg border border-border bg-muted divide-y divide-slate-200 text-xs"
    >
      {entries.map((entry) => (
        <li key={entry.id} className="px-3 py-2 space-y-0.5">
          <p className="text-foreground">
            {tRow("lastDecision", {
              status: entry.status,
              name: entry.resolved_by_name || tRow("someone"),
              date: entry.resolved_at ? formatDate(entry.resolved_at) : "",
            })}
          </p>
          {entry.note && (
            <p className="text-muted-foreground break-words">{entry.note}</p>
          )}
        </li>
      ))}
    </ol>
  );
}
