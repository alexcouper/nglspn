import { notFound } from "next/navigation";
import { useAuth } from "@/contexts/auth";
import { useRequireAuth } from "./useRequireAuth";

// Gates a moderation page. Signed-out visitors go to /login (useRequireAuth);
// signed-in non-moderators get the not-found page, as the API gives them a
// 404. This only hides the page: the API is the real check.
export function useRequireModerator() {
  const { isReady, isLoading } = useRequireAuth();
  const { user } = useAuth();

  if (isReady && !isLoading && user && !user.is_moderator) {
    notFound();
  }

  return { isReady: isReady && Boolean(user?.is_moderator), isLoading };
}
