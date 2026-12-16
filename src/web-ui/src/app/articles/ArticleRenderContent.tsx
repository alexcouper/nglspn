"use client";

import { useEffect, useMemo } from "react";
import { ArticleCover } from "./ArticleCover";
import { ArticleHeader, LeadHeader } from "./ArticleHeader";
import { ArticleInteractive } from "./ArticleInteractive";
import { ArticleMarkdown } from "./ArticleMarkdown";
import { ArticleOnward } from "./ArticleOnward";
import { leadingInteractive } from "./leading-interactive";
import type { Onward } from "./onward";
import type { Origin } from "./origin";
import "./article-markdown.css";
import { useNotifications } from "@/contexts/notifications";
import { useAuth } from "@/contexts/auth";
import type { Article } from "@/lib/api";
import { pickVariant } from "@/lib/utils";
import type { Container } from "./container";

interface Props {
  container: Container;
  article: Article;
  origin: Origin;
  onward: Onward | null;
  articleCount: number;
  channelCount: number;
  // Rendered inside the editor: nothing is marked read, since the author is
  // looking at their own draft.
  preview?: boolean;
}

export function ArticleRenderContent({
  container,
  article,
  origin,
  onward,
  articleCount,
  channelCount,
  preview = false,
}: Props) {
  const { isAuthenticated } = useAuth();
  // Through the context, not api.notifications directly: it refreshes the
  // summary afterwards, so the bell drops its count now rather than at the
  // next 30s poll.
  const { markArticleRead } = useNotifications();

  const project = container.kind === "project" ? container.project : null;
  const iconImage = project?.images?.find((img) => img.is_icon);
  const iconUrl = iconImage
    ? pickVariant(iconImage.variants, "thumb") ?? iconImage.url
    : null;

  // The cover is the one image the author picked for the article; the cards
  // show the same one. Nothing is derived from the body.
  const coverUrl = article.listing_image_url;
  const cover = coverUrl && (
    <ArticleCover src={coverUrl} crop={article.listing_crop} priority />
  );

  // A body that opens with a registered interactive block is led by that
  // block, in place of the cover. The cover stays the article's picture
  // everywhere else, and here stands in for the block while it loads, unless
  // the author wrote a stand-in of their own inside it.
  const lead = useMemo(() => leadingInteractive(article.body), [article.body]);

  useEffect(() => {
    if (!isAuthenticated || preview) return;
    markArticleRead(article.id).catch(() => {
      // Best-effort; the bell will eventually reconcile from the server.
    });
  }, [article.id, isAuthenticated, markArticleRead, preview]);

  const header = { container, article, origin, iconUrl };

  return (
    <>
      {/* Clipped sideways for the full-bleed interactive blocks; see
          `.article-interactive` in article-markdown.css. */}
      <article className="overflow-x-clip">
        {lead ? (
          <LeadHeader
            {...header}
            theme={lead.block.lead}
            stage={
              <ArticleInteractive name={lead.name}>
                {lead.content.trim() ? (
                  <ArticleMarkdown>{lead.content}</ArticleMarkdown>
                ) : (
                  cover
                )}
              </ArticleInteractive>
            }
          />
        ) : (
          <>
            <ArticleHeader {...header} rule={!cover} />
            {cover && (
              <figure className="max-w-6xl mx-auto px-4 sm:px-6 mt-6 sm:mt-10">
                {cover}
              </figure>
            )}
          </>
        )}

        <div className="max-w-[40rem] mx-auto px-4 sm:px-6 pt-8 sm:pt-12 pb-12 sm:pb-16">
          <ArticleMarkdown>{lead ? lead.rest : article.body}</ArticleMarkdown>
        </div>
      </article>

      {onward && (
        <ArticleOnward
          onward={onward}
          container={container}
          iconUrl={iconUrl}
          articleCount={articleCount}
          channelCount={channelCount}
        />
      )}
    </>
  );
}
