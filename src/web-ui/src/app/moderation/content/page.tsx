import { Suspense } from "react";
import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { ModerationContent } from "./ModerationContent";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("moderation.content");
  return { title: t("metaTitle"), robots: { index: false } };
}

// Client-rendered, as the queue is. The Suspense boundary is what
// `useSearchParams` needs for the page to build statically.
export default function ModerationContentPage() {
  return (
    <main className="min-h-screen bg-muted pt-14">
      <Suspense>
        <ModerationContent />
      </Suspense>
    </main>
  );
}
