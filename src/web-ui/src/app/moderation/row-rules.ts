import type { ModerationRow } from "@/lib/api";

function hasOpenItem(row: ModerationRow): boolean {
  return row.item?.status === "open";
}

/** Changed by its author after the last decision on it. Never-reviewed
 *  content is not "edited since review". */
export function isEditedSinceReview(row: ModerationRow): boolean {
  const decidedAt = row.last_decision?.resolved_at;
  if (!decidedAt) return false;
  return new Date(row.content_edited_at) > new Date(decidedAt);
}

/** Accept would change nothing: already accepted and live, nothing waiting,
 *  and not edited since. Accepting an edited subject records that the edit was
 *  looked at, so it stays on offer then. */
export function acceptIsNoOp(row: ModerationRow): boolean {
  return (
    row.is_live &&
    row.last_decision?.status === "accepted" &&
    !hasOpenItem(row) &&
    !isEditedSinceReview(row)
  );
}

/** Reject would change nothing: already rejected and hidden, nothing waiting. */
export function rejectIsNoOp(row: ModerationRow): boolean {
  return (
    !row.is_live && row.last_decision?.status === "rejected" && !hasOpenItem(row)
  );
}

/** Where "View" goes, or null for no link. The public page 404s on a hidden
 *  article or project (it is fetched without a token), so those open the
 *  moderator preview. A hidden discussion is not in its public thread at all,
 *  and has no page of its own: the row, with its full text, is the preview. */
export function viewHref(row: ModerationRow): string | null {
  if (row.is_live) return row.link;
  if (row.type === "discussion") return null;
  return `/moderation/preview/${row.type}/${row.id}`;
}

/** A hidden discussion can only be read in its row, so the row opens on its
 *  whole text. */
export function opensOnFullText(row: ModerationRow): boolean {
  return row.type === "discussion" && !row.is_live;
}
