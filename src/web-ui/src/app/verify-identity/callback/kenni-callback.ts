import { api, type User } from "@/lib/api";
import { ApiRequestError, AuthExpiredError } from "@/lib/api/base";

export type KenniCallbackFailure = "loggedOut" | "taken" | "unavailable" | "failed";

export type KenniCallbackResult =
  | { ok: true; user: User }
  | { ok: false; failure: KenniCallbackFailure };

// The backend consumes a state on its first use, success or not, so a second
// POST with the same one always fails. React's strict mode runs effects twice
// in development, and a remount would run them again; keying the request by
// state here makes every caller share the first request's answer.
const attempts = new Map<string, Promise<KenniCallbackResult>>();

export function completeKenniVerificationOnce(
  code: string,
  state: string,
): Promise<KenniCallbackResult> {
  let attempt = attempts.get(state);
  if (!attempt) {
    attempt = api.auth.completeKenniVerification(code, state).then(
      (user): KenniCallbackResult => ({ ok: true, user }),
      (err): KenniCallbackResult => ({ ok: false, failure: classify(err) }),
    );
    attempts.set(state, attempt);
  }
  return attempt;
}

function classify(err: unknown): KenniCallbackFailure {
  if (err instanceof AuthExpiredError) return "loggedOut";
  if (err instanceof ApiRequestError) {
    if (err.status === 409) return "taken";
    if (err.status === 503) return "unavailable";
  }
  return "failed";
}
