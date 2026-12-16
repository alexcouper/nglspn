"use client";

import { useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { api, CONTENT_STATES, SUBJECT_TYPES } from "@/lib/api";
import type {
  ContentFilters,
  ContentState,
  ModerationQueuePage,
  ModerationRow,
  ModerationSubjectType,
  RejectInput,
  TrustLevel,
} from "@/lib/api";
import { useToasts } from "@/contexts/toasts";
import { useRequireModerator } from "@/hooks/useRequireModerator";
import { ModerationHeader } from "../ModerationNav";
import { ModerationRowCard } from "../ModerationRowCard";
import { useModerationActions } from "../useModerationActions";

function oneOf<T extends string>(
  allowed: readonly T[],
  value: string | null,
): T | undefined {
  return allowed.find((candidate) => candidate === value);
}

// The filters live in the URL, so a filtered view can be linked, reloaded and
// gone back to. Anything unrecognised is dropped rather than sent.
export function filtersFromQuery(params: URLSearchParams): ContentFilters {
  const page = Number.parseInt(params.get("page") ?? "", 10);
  return {
    type: oneOf(SUBJECT_TYPES, params.get("type")),
    state: oneOf(CONTENT_STATES, params.get("state")),
    author: params.get("author")?.trim() || undefined,
    q: params.get("q")?.trim() || undefined,
    page: page > 1 ? page : undefined,
  };
}

export function queryFromFilters(filters: ContentFilters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  return params.toString();
}

export function ModerationContent() {
  const { isReady } = useRequireModerator();
  const t = useTranslations("moderation.content");
  const tQueue = useTranslations("moderation.queue");
  const { showToast } = useToasts();
  const actions = useModerationActions();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const queryKey = searchParams.toString();
  const filters = useMemo(
    () => filtersFromQuery(new URLSearchParams(queryKey)),
    [queryKey],
  );
  const page = filters.page ?? 1;

  // Tagged with the query it answers, so a new query shows the skeleton
  // until its own answer arrives.
  const [loaded, setLoaded] = useState<{
    key: string;
    page: ModerationQueuePage;
  } | null>(null);
  const result = loaded?.key === queryKey ? loaded.page : null;
  const setResult = (
    update: (current: ModerationQueuePage | null) => ModerationQueuePage | null,
  ) =>
    setLoaded((current) => {
      if (!current) return current;
      const page = update(current.page);
      return page && { ...current, page };
    });

  useEffect(() => {
    if (!isReady) return;
    let cancelled = false;
    api.moderation
      .listContent(filters)
      .then((page) => {
        if (!cancelled) setLoaded({ key: queryKey, page });
      })
      .catch(() => {
        if (cancelled) return;
        showToast({ kind: "error", title: t("loadFailed") });
      });
    return () => {
      cancelled = true;
    };
  }, [isReady, filters, queryKey, showToast, t]);

  if (!isReady) return null;

  const navigate = (next: ContentFilters) => {
    const query = queryFromFilters(next);
    router.replace(query ? `${pathname}?${query}` : pathname);
  };

  // Any filter change starts again at page 1.
  const refine = (change: Partial<ContentFilters>) =>
    navigate({ ...filters, ...change, page: undefined });

  const replaceRow = (decided: ModerationRow) =>
    setResult(
      (current) =>
        current && {
          ...current,
          rows: current.rows.map((r) =>
            r.type === decided.type && r.id === decided.id ? decided : r,
          ),
        },
    );

  const updateAuthorTrust = (authorId: string, level: TrustLevel) =>
    setResult(
      (current) =>
        current && {
          ...current,
          rows: current.rows.map((r) =>
            r.author?.id === authorId
              ? { ...r, author: { ...r.author, trust_level: level } }
              : r,
          ),
        },
    );

  // A decided row stays where it is, showing its new state, so a decision
  // can be undone without hunting for it.
  const accept = async (row: ModerationRow) => {
    const decided = await actions.accept(row);
    if (decided) replaceRow(decided);
    return decided;
  };

  const reject = async (row: ModerationRow, input: RejectInput) => {
    const decided = await actions.reject(row, input);
    if (decided) {
      replaceRow(decided);
      if (decided.author) updateAuthorTrust(decided.author.id, decided.author.trust_level);
    }
    return decided;
  };

  const changeTrust = async (authorId: string, name: string, level: TrustLevel) => {
    const user = await actions.setTrustLevel(authorId, name, level);
    if (user) updateAuthorTrust(user.id, user.trust_level);
  };

  const hasFilters = Boolean(filters.type || filters.state || filters.author || filters.q);

  return (
    <>
      <ModerationHeader title={t("title")} subtitle={t("subtitle")} />
      <section className="py-8 px-4 sm:px-6">
        <div className="max-w-3xl mx-auto space-y-4">
          <form
            aria-label={t("filtersLabel")}
            className="bg-white rounded-xl border border-border p-4 grid gap-3 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              const text = (name: string) =>
                String(form.get(name) ?? "").trim() || undefined;
              refine({ author: text("author"), q: text("q") });
            }}
          >
            <label className="block">
              <span className="label">{t("typeLabel")}</span>
              <select
                className="input"
                name="type"
                value={filters.type ?? ""}
                onChange={(e) =>
                  refine({
                    type: (e.target.value || undefined) as
                      | ModerationSubjectType
                      | undefined,
                  })
                }
              >
                <option value="">{t("any")}</option>
                {SUBJECT_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {t(`types.${type}`)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="label">{t("stateLabel")}</span>
              <select
                className="input"
                name="state"
                value={filters.state ?? ""}
                onChange={(e) =>
                  refine({
                    state: (e.target.value || undefined) as ContentState | undefined,
                  })
                }
              >
                <option value="">{t("any")}</option>
                {CONTENT_STATES.map((state) => (
                  <option key={state} value={state}>
                    {t(`states.${state}`)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="label">{t("authorLabel")}</span>
              {/* Uncontrolled, keyed by the URL's value: back and forward
                  put the field back to what the URL says. */}
              <input
                key={filters.author ?? ""}
                type="search"
                className="input"
                name="author"
                placeholder={t("authorPlaceholder")}
                defaultValue={filters.author ?? ""}
              />
            </label>
            <label className="block">
              <span className="label">{t("qLabel")}</span>
              <input
                key={filters.q ?? ""}
                type="search"
                className="input"
                name="q"
                placeholder={t("qPlaceholder")}
                defaultValue={filters.q ?? ""}
              />
            </label>
            <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
              <button type="submit" className="btn-primary !px-4 !py-1.5">
                {t("search")}
              </button>
              {hasFilters && (
                <button
                  type="button"
                  className="btn-ghost !px-3 !py-1.5"
                  onClick={() => navigate({})}
                >
                  {t("clear")}
                </button>
              )}
              {result && (
                <span className="text-sm text-muted-foreground ml-auto">
                  {t("total", { count: result.total })}
                </span>
              )}
            </div>
          </form>

          {result === null ? (
            <div className="space-y-3" aria-hidden>
              {[0, 1, 2].map((i) => (
                <div key={i} className="skeleton rounded-xl h-32" />
              ))}
            </div>
          ) : result.rows.length === 0 ? (
            <div className="bg-white rounded-xl border border-border px-6 py-16 text-center">
              <p className="text-sm text-muted-foreground">{t("empty")}</p>
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-border divide-y divide-slate-100 overflow-hidden">
              {result.rows.map((row) => (
                <ModerationRowCard
                  key={`${row.type}:${row.id}`}
                  row={row}
                  onAccept={accept}
                  onReject={reject}
                  onTrustChange={changeTrust}
                  withHistory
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
                onClick={() => navigate({ ...filters, page: page - 1 })}
              >
                {tQueue("previous")}
              </button>
              <span className="text-muted-foreground">
                {tQueue("pageOf", { page, pages: result.pages })}
              </span>
              <button
                type="button"
                className="btn-secondary !px-3 !py-1.5"
                disabled={page >= result.pages}
                onClick={() => navigate({ ...filters, page: page + 1 })}
              >
                {tQueue("next")}
              </button>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
