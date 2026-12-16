import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { ModerationPreview } from "../../ModerationPreview";

interface PageProps {
  params: Promise<{ type: string; id: string }>;
}

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("moderation.preview");
  return { title: t("metaTitle"), robots: { index: false } };
}

export default async function ModerationPreviewPage({ params }: PageProps) {
  const { type, id } = await params;
  return <ModerationPreview type={type} id={id} />;
}
