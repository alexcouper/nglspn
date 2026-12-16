"use client";

import { useCallback } from "react";
import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import type {
  ModerationRow,
  ModerationUser,
  RejectInput,
  TrustLevel,
} from "@/lib/api";
import { useToasts } from "@/contexts/toasts";

// Decisions and trust changes, with their toasts. Each resolves to the
// server's answer, or null when it failed and the error toast is already up.
export function useModerationActions() {
  const t = useTranslations("moderation.toasts");
  const tTrust = useTranslations("moderation.trust.levels");
  const { showToast } = useToasts();

  const failed = useCallback(
    (title: string) => {
      showToast({ kind: "error", title });
      return null;
    },
    [showToast],
  );

  const accept = useCallback(
    async (row: ModerationRow): Promise<ModerationRow | null> => {
      try {
        const decided = await api.moderation.accept(row.type, row.id);
        showToast({ title: t("accepted", { title: row.title }) });
        return decided;
      } catch {
        return failed(t("decisionFailed"));
      }
    },
    [failed, showToast, t],
  );

  const reject = useCallback(
    async (
      row: ModerationRow,
      input: RejectInput,
    ): Promise<ModerationRow | null> => {
      try {
        const decided = await api.moderation.reject(row.type, row.id, input);
        const message = input.distrust_author
          ? "rejectedAndDistrusted"
          : "rejected";
        showToast({ title: t(message, { title: row.title }) });
        return decided;
      } catch {
        return failed(t("decisionFailed"));
      }
    },
    [failed, showToast, t],
  );

  const setTrustLevel = useCallback(
    async (
      userId: string,
      name: string,
      level: TrustLevel,
    ): Promise<ModerationUser | null> => {
      try {
        const user = await api.moderation.setTrustLevel(userId, level);
        showToast({ title: t("trustChanged", { name, level: tTrust(level) }) });
        return user;
      } catch {
        return failed(t("trustFailed"));
      }
    },
    [failed, showToast, t, tTrust],
  );

  return { accept, reject, setTrustLevel };
}
