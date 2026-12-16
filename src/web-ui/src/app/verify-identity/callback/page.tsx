"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useAuth } from "@/contexts/auth";
import { api } from "@/lib/api";
import { getPostAuthDestination } from "@/lib/auth-routing";
import { SITE_EMAIL } from "@/lib/constants";
import {
  completeKenniVerificationOnce,
  type KenniCallbackFailure,
} from "./kenni-callback";

type Problem = KenniCallbackFailure | "cancelled" | "incomplete";

// Kenni sends the browser here with ?code&state, or with ?error when the
// person backed out. This page does not use useRequireAuth: that hook sends
// anyone with a pending onboarding step to /onboarding, which is everyone who
// lands here.
export default function VerifyIdentityCallbackPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const t = useTranslations("auth.verifyIdentityCallback");
  const tc = useTranslations("common.actions");
  const { isLoading, isAuthenticated, refreshUser, logout } = useAuth();
  const [failure, setFailure] = useState<KenniCallbackFailure | null>(null);

  const kenniError = searchParams.get("error");
  const code = searchParams.get("code");
  const state = searchParams.get("state");

  // On a fresh page load the access token is read from storage or restored
  // from the refresh cookie; isLoading covers that. A token without a loaded
  // user (the backend was briefly unreachable) is still worth trying with.
  const hasSession = isAuthenticated || api.isAuthenticated();
  const canSubmit = !kenniError && !!code && !!state && !isLoading && hasSession;

  // Kept in refs so that a new identity from a re-render does not re-run the
  // effect below and cancel the redirect it is about to make.
  const refreshUserRef = useRef(refreshUser);
  const routerRef = useRef(router);
  useEffect(() => {
    refreshUserRef.current = refreshUser;
    routerRef.current = router;
  });

  useEffect(() => {
    if (!canSubmit || !code || !state) return;
    let active = true;
    completeKenniVerificationOnce(code, state).then(async (result) => {
      if (!active) return;
      if (result.ok) {
        const freshUser = await refreshUserRef.current().catch(() => null);
        if (active) {
          routerRef.current.replace(getPostAuthDestination(freshUser ?? result.user));
        }
        return;
      }
      // A callback from another tab may have verified the account first, and
      // the backend then refuses this one. That user belongs past the step.
      const freshUser =
        result.failure === "loggedOut"
          ? null
          : await refreshUserRef.current().catch(() => null);
      if (!active) return;
      if (freshUser?.identity_verified_at) {
        routerRef.current.replace(getPostAuthDestination(freshUser));
      } else {
        setFailure(result.failure);
      }
    });
    return () => {
      active = false;
    };
  }, [canSubmit, code, state]);

  let problem: Problem | null = null;
  if (kenniError) problem = "cancelled";
  else if (!code || !state) problem = "incomplete";
  else if (failure) problem = failure;
  else if (!isLoading && !hasSession) problem = "loggedOut";

  if (!problem) {
    return (
      <main className="min-h-screen bg-muted flex items-center justify-center">
        <div className="text-muted-foreground text-sm">{t("verifying")}</div>
      </main>
    );
  }

  const handleSwitchAccount = async () => {
    await logout();
    router.replace("/login");
  };

  return (
    <main className="min-h-screen bg-muted flex items-center justify-center px-4 pt-14">
      <div className="w-full max-w-sm">
        <div className="text-center mb-8">
          <h1 className="text-2xl font-semibold text-foreground tracking-tight">
            {t("failedTitle")}
          </h1>
        </div>

        <div className="bg-white border border-border rounded-xl p-6 shadow-sm">
          <div className="space-y-4">
            <div
              role="alert"
              className="bg-red-50 border border-red-200 text-red-700 px-3 py-2.5 rounded-lg text-sm text-center"
            >
              {t(problem)}
            </div>

            {problem === "taken" && (
              <>
                <p className="text-sm text-muted-foreground text-center">
                  {t.rich("takenHelp", {
                    link: (chunks) => (
                      <a
                        href={`mailto:${SITE_EMAIL}`}
                        className="text-accent hover:text-accent-hover underline underline-offset-2"
                      >
                        {chunks}
                      </a>
                    ),
                  })}
                </p>
                <button
                  type="button"
                  onClick={handleSwitchAccount}
                  className="btn-primary w-full py-2.5"
                >
                  {t("switchAccount")}
                </button>
              </>
            )}

            {problem === "loggedOut" && (
              <Link href="/login" className="btn-primary block w-full py-2.5 text-center">
                {t("logIn")}
              </Link>
            )}

            {problem !== "taken" && problem !== "loggedOut" && (
              <Link href="/onboarding" className="btn-primary block w-full py-2.5 text-center">
                {tc("retry")}
              </Link>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
