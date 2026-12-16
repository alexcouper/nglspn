"use client";

import { useTranslations } from "next-intl";

export function Pager({
  page,
  pages,
  onChange,
}: {
  page: number;
  pages: number;
  onChange: (page: number) => void;
}) {
  const t = useTranslations("moderation.queue");
  if (pages <= 1) return null;
  return (
    <div className="flex items-center justify-between gap-2 text-sm">
      <button
        type="button"
        className="btn-secondary !px-3 !py-1.5"
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
      >
        {t("previous")}
      </button>
      <span className="text-muted-foreground">{t("pageOf", { page, pages })}</span>
      <button
        type="button"
        className="btn-secondary !px-3 !py-1.5"
        disabled={page >= pages}
        onClick={() => onChange(page + 1)}
      >
        {t("next")}
      </button>
    </div>
  );
}
