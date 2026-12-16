import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { ModerationUsers } from "./ModerationUsers";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("moderation.users");
  return { title: t("metaTitle"), robots: { index: false } };
}

export default function ModerationUsersPage() {
  return (
    <main className="min-h-screen bg-muted pt-14">
      <ModerationUsers />
    </main>
  );
}
