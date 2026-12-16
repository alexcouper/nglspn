"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { api } from "@/lib/api";
import type { Article, Project } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/base";
import { useRequireModerator } from "@/hooks/useRequireModerator";
import { ArticleRenderContent } from "@/app/articles/ArticleRenderContent";
import {
  authorContainer,
  projectContainer,
  type Container,
} from "@/app/articles/container";
import { resolveOrigin } from "@/app/articles/origin";
import { ProjectDetailContent } from "@/app/projects/[slug]/ProjectDetailContent";

type Loaded =
  | { kind: "article"; article: Article; container: Container }
  | { kind: "project"; project: Project };

type Status = "loading" | "notFound" | "failed";

// What a reader would see, for a moderator, whether or not it is hidden. The
// public pages fetch on the server without a token, so they 404 on hidden
// content; this fetches in the browser with the moderator's token instead.
async function load(type: string, id: string): Promise<Loaded | null> {
  if (type === "article") {
    const article = await api.moderation.getArticle(id);
    if (article.project) {
      const project = await api.projects.get(article.project.id);
      return { kind: "article", article, container: projectContainer(project) };
    }
    if (!article.author) return null;
    return { kind: "article", article, container: authorContainer(article.author) };
  }
  if (type === "project") {
    // The project route already lets a moderator read a submitted project.
    return { kind: "project", project: await api.projects.get(id) };
  }
  return null;
}

function isLive(loaded: Loaded): boolean {
  return loaded.kind === "article"
    ? loaded.article.is_globally_visible
    : loaded.project.status === "approved";
}

export function ModerationPreview({ type, id }: { type: string; id: string }) {
  const { isReady } = useRequireModerator();
  const t = useTranslations("moderation.preview");
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [status, setStatus] = useState<Status>("loading");

  useEffect(() => {
    if (!isReady) return;
    let cancelled = false;
    load(type, id)
      .then((result) => {
        if (cancelled) return;
        setLoaded(result);
        if (!result) setStatus("notFound");
      })
      .catch((err) => {
        if (cancelled) return;
        setStatus(
          err instanceof ApiRequestError && err.status === 404 ? "notFound" : "failed",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [isReady, type, id]);

  if (!isReady) return null;

  const banner = (
    <div className="bg-amber-50 border-b border-amber-200 px-4 sm:px-6 py-3">
      <div className="max-w-4xl mx-auto flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <p className="font-medium text-amber-900">
          {loaded && isLive(loaded) ? t("bannerLive") : t("banner")}
        </p>
        <Link href="/moderation/content" className="text-amber-900 underline ml-auto">
          {t("back")}
        </Link>
      </div>
    </div>
  );

  if (!loaded) {
    return (
      <main className="min-h-screen bg-muted pt-14">
        {banner}
        <div className="max-w-3xl mx-auto px-4 sm:px-6 py-16">
          {status === "loading" ? (
            <div className="skeleton rounded-xl h-64" aria-hidden />
          ) : (
            <p className="text-sm text-muted-foreground text-center">
              {status === "notFound" ? t("notFound") : t("loadFailed")}
            </p>
          )}
        </div>
      </main>
    );
  }

  if (loaded.kind === "project") {
    return (
      <main className="min-h-screen bg-muted pt-14">
        {banner}
        <ProjectDetailContent project={loaded.project} projectId={loaded.project.id} />
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-white pt-14">
      {banner}
      <ArticleRenderContent
        container={loaded.container}
        article={loaded.article}
        origin={resolveOrigin(undefined, loaded.container)}
        onward={null}
        articleCount={0}
        channelCount={0}
        preview
      />
    </main>
  );
}
