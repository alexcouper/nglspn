"use client";

import { useState, useCallback, useEffect, useId, useRef } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { InformationCircleIcon, XMarkIcon } from "@heroicons/react/24/outline";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/base";
import { redirectBrowserTo } from "@/lib/browser-navigation";

interface VerifyIdentityStepProps {
  onComplete: () => void;
}

const FOCUS_RING =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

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
    <div className="text-center">
      <h1 className="text-2xl font-semibold text-foreground tracking-tight mb-6">
        {t("title")}
      </h1>

      {error && (
        <div
          role="alert"
          className="bg-red-50 border border-red-200 text-red-700 px-3 py-2.5 rounded-lg text-sm mb-4"
        >
          {error}
        </div>
      )}

      <button
        type="button"
        onClick={handleStart}
        disabled={isStarting}
        className={`btn-primary w-full py-3 text-balance ${FOCUS_RING}`}
      >
        {isStarting ? t("starting") : t("start")}
      </button>

      <WhyWeAsk />
    </div>
  );
}

// A disclosure rather than the shared Tooltip: the panel holds a link, and
// Tooltip closes on blur, so a keyboard user could never tab into it.
function WhyWeAsk() {
  const t = useTranslations("auth.verifyIdentity.why");
  const tc = useTranslations("common.actions");
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (!wrapperRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setOpen(false);
      triggerRef.current?.focus();
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={wrapperRef} className="relative mt-4">
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((prev) => !prev)}
        className={`inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-sm text-muted-foreground hover:text-foreground transition-colors ${FOCUS_RING}`}
      >
        <InformationCircleIcon aria-hidden="true" className="w-4 h-4" />
        {t("toggle")}
      </button>

      <div
        id={panelId}
        hidden={!open}
        className="absolute z-10 left-0 right-0 top-full mt-2 rounded-xl bg-surface border border-border shadow-lg p-4 pr-10 text-left text-sm text-pretty space-y-2"
      >
        <span
          aria-hidden="true"
          className="absolute -top-1.5 left-1/2 -translate-x-1/2 w-3 h-3 rotate-45 bg-surface border-l border-t border-border"
        />
        <ol className="list-decimal pl-5 space-y-1 text-foreground marker:text-muted-foreground">
          <li>{t("reasons.connection")}</li>
          <li>{t("reasons.oneAccount")}</li>
        </ol>
        <p className="text-muted-foreground pt-1">{t("storage")}</p>
        <p>
          <Link
            href="/privacy"
            className={`rounded-sm text-accent hover:text-accent-hover underline underline-offset-2 ${FOCUS_RING}`}
          >
            {t("privacy")}
          </Link>
        </p>
        <button
          type="button"
          aria-label={tc("close")}
          onClick={() => {
            setOpen(false);
            triggerRef.current?.focus();
          }}
          className={`absolute top-2 right-2 inline-flex items-center justify-center w-7 h-7 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-colors ${FOCUS_RING}`}
        >
          <XMarkIcon aria-hidden="true" className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
