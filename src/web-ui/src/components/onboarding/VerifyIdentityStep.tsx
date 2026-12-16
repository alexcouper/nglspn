"use client";

import { useState, useCallback } from "react";
import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/base";
import { redirectBrowserTo } from "@/lib/browser-navigation";

interface VerifyIdentityStepProps {
  onComplete: () => void;
}

export function VerifyIdentityStep({ onComplete }: VerifyIdentityStepProps) {
  const t = useTranslations("auth.verifyIdentity");
  const [isStarting, setIsStarting] = useState(false);
  const [error, setError] = useState("");

  const handleStart = useCallback(async () => {
    setError("");
    setIsStarting(true);

    try {
      const { authorize_url } = await api.auth.startKenniVerification();
      // The page is leaving; isStarting stays set so the button can't fire twice.
      redirectBrowserTo(authorize_url);
      return;
    } catch (err) {
      const status = err instanceof ApiRequestError ? err.status : undefined;
      if (status === 400 || status === 404) {
        // 400: already verified. 404: Kenni switched off. Either way the step
        // should no longer be pending, and refreshing the user moves on.
        onComplete();
      } else if (status === 429) {
        setError(t("errors.rateLimited"));
      } else if (status === 503) {
        setError(t("errors.unavailable"));
      } else {
        setError(t("errors.startFailed"));
      }
    }
    setIsStarting(false);
  }, [onComplete, t]);

  return (
    <>
      <div className="text-center mb-8">
        <h1 className="text-2xl font-semibold text-foreground tracking-tight">
          {t("title")}
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          {t("subtitle")}
        </p>
      </div>

      <div className="bg-white border border-border rounded-xl p-6 shadow-sm">
        <div className="space-y-4">
          {error && (
            <div
              role="alert"
              className="bg-red-50 border border-red-200 text-red-700 px-3 py-2.5 rounded-lg text-sm text-center"
            >
              {error}
            </div>
          )}

          <p className="text-sm text-muted-foreground text-center">
            {t("howItWorks")}
          </p>

          <button
            type="button"
            onClick={handleStart}
            disabled={isStarting}
            className="btn-primary w-full py-2.5"
          >
            {isStarting ? t("starting") : t("start")}
          </button>
        </div>
      </div>
    </>
  );
}
