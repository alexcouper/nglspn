import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { ModerationQueue } from "./ModerationQueue";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("moderation.queue");
  return { title: t("metaTitle"), robots: { index: false } };
}

// Client-rendered: who may see it is known only once the signed-in user has
// loaded, and the header must not flash for someone about to get a 404.
export default function ModerationPage() {
  return (
    <main className="min-h-screen bg-muted pt-14">
      <ModerationQueue />
    </main>
  );
}
