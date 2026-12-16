"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import type { ModerationUser, ModerationUserPage, TrustLevel } from "@/lib/api";
import { useToasts } from "@/contexts/toasts";
import { useRequireModerator } from "@/hooks/useRequireModerator";
import { formatDate } from "@/lib/utils";
import { ModerationHeader } from "../ModerationNav";
import { Pager } from "../Pager";
import { TrustLevelSelect } from "../TrustLevelSelect";
import { useModerationActions } from "../useModerationActions";

const SEARCH_DELAY_MS = 250;

export function ModerationUsers() {
  const { isReady } = useRequireModerator();
  const t = useTranslations("moderation.users");
  const tRow = useTranslations("moderation.row");
  const { showToast } = useToasts();
  const { setTrustLevel } = useModerationActions();
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<ModerationUserPage | null>(null);
  const [saving, setSaving] = useState<string | null>(null);

  useEffect(() => {
    if (!isReady) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api.moderation
        .searchUsers(query.trim(), page)
        .then((loaded) => {
          if (!cancelled) setResult(loaded);
        })
        .catch(() => {
          if (!cancelled) showToast({ kind: "error", title: t("loadFailed") });
        });
    }, SEARCH_DELAY_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [isReady, query, page, showToast, t]);

  if (!isReady) return null;

  const change = async (user: ModerationUser, level: TrustLevel) => {
    setSaving(user.id);
    const name = user.name || tRow("unnamedAuthor");
    const updated = await setTrustLevel(user.id, name, level);
    setSaving(null);
    if (updated) {
      setResult(
        (current) =>
          current && {
            ...current,
            rows: current.rows.map((u) => (u.id === updated.id ? updated : u)),
          },
      );
    }
  };

  return (
    <>
      <ModerationHeader title={t("title")} subtitle={t("subtitle")} />
      <section className="py-8 px-4 sm:px-6">
        <div className="max-w-3xl mx-auto space-y-4">
          <input
            type="search"
            className="input"
            aria-label={t("searchLabel")}
            placeholder={t("searchPlaceholder")}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
          />

          {result === null ? (
            <div className="space-y-3" aria-hidden>
              {[0, 1, 2].map((i) => (
                <div key={i} className="skeleton rounded-xl h-16" />
              ))}
            </div>
          ) : result.rows.length === 0 ? (
            <div className="bg-white rounded-xl border border-border px-6 py-16 text-center">
              <p className="text-sm text-muted-foreground">{t("empty")}</p>
            </div>
          ) : (
            <ul className="bg-white rounded-xl border border-border divide-y divide-slate-100 overflow-hidden">
              {result.rows.map((user) => {
                const name = user.name || tRow("unnamedAuthor");
                return (
                  <li
                    key={user.id}
                    className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-foreground break-words">
                        {name}
                        {user.is_moderator && (
                          <span className="badge badge-accent ml-2">
                            {t("moderator")}
                          </span>
                        )}
                      </p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {tRow("joined", { date: formatDate(user.joined_at) })}
                        {" · "}
                        {t("openItems", { count: user.open_item_count })}
                      </p>
                    </div>
                    <TrustLevelSelect
                      label={tRow("authorPanelLabel", { name })}
                      value={user.trust_level}
                      disabled={saving === user.id}
                      onChange={(level) => change(user, level)}
                    />
                  </li>
                );
              })}
            </ul>
          )}

          {result && (
            <Pager page={page} pages={result.pages} onChange={setPage} />
          )}
        </div>
      </section>
    </>
  );
}
