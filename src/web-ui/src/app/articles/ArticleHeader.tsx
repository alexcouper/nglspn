"use client";

import type { CSSProperties, ReactNode } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { ChevronLeftIcon } from "@heroicons/react/24/outline";
import { Avatar } from "@/components/Avatar";
import type { Article } from "@/lib/api";
import { formatDate, getAuthorName } from "@/lib/utils";
import { type Container, containerHref, containerTitle } from "./container";
import type { LeadTheme } from "./interactive/types";
import type { Origin } from "./origin";
import { readingMinutes } from "./read-time";

interface HeaderProps {
  container: Container;
  article: Article;
  origin: Origin;
  iconUrl: string | null;
}

// Past this a title steps down a size.
const LONG_TITLE = 70;

/** The article's usual header: white, centred on wider screens. */
export function ArticleHeader({
  container,
  article,
  origin,
  iconUrl,
  rule,
}: HeaderProps & {
  // The accent rule that closes the header when no picture follows it.
  rule: boolean;
}) {
  const standfirst = article.summary || article.summary_display;
  const isLongTitle = article.title.length > LONG_TITLE;

  return (
    <header className="px-4 sm:px-6 pt-4 sm:pt-10">
      <div className="max-w-6xl mx-auto">
        <div className="mb-6 sm:mb-10">
          <BackLink
            origin={origin}
            className="border-border bg-white hover:border-accent hover:text-accent"
          />
        </div>

        <div className="sm:text-center">
          <DraftBadge article={article} />
          <ContainerLink
            container={container}
            article={article}
            iconUrl={iconUrl}
            className="hover:text-accent"
            channelClassName="text-muted-foreground"
          />

          <h1
            className={`mt-4 font-semibold tracking-tight text-balance sm:mx-auto ${
              isLongTitle
                ? "text-[1.625rem] sm:text-4xl sm:max-w-[40rem]"
                : "text-3xl sm:text-5xl sm:max-w-[46rem]"
            }`}
          >
            {article.title}
          </h1>

          {standfirst && (
            <p className="mt-4 text-lg text-muted-foreground sm:mx-auto sm:max-w-[34rem] text-pretty">
              {standfirst}
            </p>
          )}

          <Byline
            article={article}
            className="mt-7 text-muted-foreground"
            nameClassName="text-foreground hover:text-accent"
            initialsClassName="bg-accent-subtle text-accent-hover"
          />

          {rule && (
            <div className="mt-8 sm:mt-10 h-[3px] w-12 rounded-full bg-accent sm:mx-auto" />
          )}
        </div>
      </div>
    </header>
  );
}

// For a block that declares no theme: the site's own dark.
const NEUTRAL_LEAD: LeadTheme = {
  edge: "#0f172a",
  ground: "#0f172a",
  ink: "#f8fafc",
  muted: "rgb(248 250 252 / 0.7)",
  accent: "#a5b4fc",
  displayFont: "inherit",
};

/**
 * The header of an article that opens with an interactive block, dressed in
 * the block's palette and face so block and title read as one piece.
 *
 * On wide screens the block comes first and the title band continues out of
 * its bottom edge. Below `lg` a block is usually a tall portrait scene that
 * would push the title several screens down, so the title comes first and
 * the block follows it. The DOM order is the narrow one, which also keeps the
 * article's h1 ahead of any heading inside the block.
 */
export function LeadHeader({
  container,
  article,
  origin,
  iconUrl,
  theme = NEUTRAL_LEAD,
  stage,
}: HeaderProps & { theme?: LeadTheme; stage: ReactNode }) {
  const standfirst = article.summary || article.summary_display;
  const vars = {
    "--lead-edge": theme.edge,
    "--lead-ground": theme.ground,
    "--lead-ink": theme.ink,
    "--lead-muted": theme.muted,
    "--lead-accent": theme.accent,
    "--lead-display": theme.displayFont,
  } as CSSProperties;

  return (
    <div
      className="flex flex-col bg-[var(--lead-ground)] text-[color:var(--lead-ink)]"
      style={vars}
      data-testid="article-lead"
    >
      <div className="px-4 sm:px-6 py-3 sm:py-4">
        <div className="max-w-6xl mx-auto flex items-center justify-between gap-4">
          <BackLink
            origin={origin}
            className="shrink-0 border-[color:var(--lead-muted)]/40 bg-transparent hover:border-[color:var(--lead-accent)] hover:text-[color:var(--lead-accent)]"
          />
          <ContainerLink
            container={container}
            article={article}
            iconUrl={iconUrl}
            className="min-w-0 truncate hover:text-[color:var(--lead-accent)]"
            channelClassName="text-[color:var(--lead-muted)]"
          />
        </div>
      </div>

      <header className="lg:order-1 px-4 sm:px-6 pt-6 pb-10 sm:pt-10 sm:pb-12 lg:pt-14 lg:pb-16 lg:bg-[linear-gradient(var(--lead-edge),var(--lead-ground)_9rem)]">
        <div className="max-w-6xl mx-auto sm:text-center">
          <DraftBadge article={article} />
          <h1 className="[font-family:var(--lead-display)] font-normal text-[2.125rem] leading-[1.1] sm:text-[2.5rem] lg:text-[2.75rem] tracking-[-0.01em] text-balance sm:mx-auto sm:max-w-[44rem]">
            {article.title}
          </h1>
          {standfirst && (
            <p className="mt-4 text-lg text-[color:var(--lead-muted)] sm:mx-auto sm:max-w-[34rem] text-pretty">
              {standfirst}
            </p>
          )}
          <Byline
            article={article}
            className="mt-6 lg:mt-8 text-[color:var(--lead-muted)]"
            nameClassName="text-[color:var(--lead-ink)] hover:text-[color:var(--lead-accent)]"
            initialsClassName="bg-[color:var(--lead-accent)]/15 text-[color:var(--lead-accent)]"
          />
        </div>
      </header>

      {stage}
    </div>
  );
}

function BackLink({ origin, className }: { origin: Origin; className: string }) {
  const t = useTranslations("articles.render");
  return (
    <Link
      href={origin.href}
      className={`inline-flex items-center gap-1.5 pl-2 pr-3 py-1.5 text-sm font-medium rounded-full border transition-colors ${className}`}
    >
      <ChevronLeftIcon className="w-4 h-4" />
      {origin.kind === "container" ? origin.title : t("backToDiscover")}
    </Link>
  );
}

function DraftBadge({ article }: { article: Article }) {
  const t = useTranslations("articles.render");
  if (article.state === "published") return null;
  return (
    <div className="mb-4 inline-flex items-center gap-2 px-2.5 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 text-xs font-medium">
      {t("draftBadge")}
    </div>
  );
}

// Where the article lives: the project's icon and title, or the author's
// avatar and name. A person's channel is a placeholder, so only a project's
// is shown.
function ContainerLink({
  container,
  article,
  iconUrl,
  className,
  channelClassName,
}: {
  container: Container;
  article: Article;
  iconUrl: string | null;
  className: string;
  channelClassName: string;
}) {
  const project = container.kind === "project" ? container.project : null;
  return (
    <Link
      href={containerHref(container)}
      className={`inline-flex items-center gap-2 text-sm font-medium transition-colors ${className}`}
      data-testid="article-container"
    >
      {project ? (
        iconUrl && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={iconUrl}
            alt=""
            className="w-6 h-6 rounded object-cover border border-border"
          />
        )
      ) : (
        <Avatar
          src={container.kind === "author" ? container.author.avatar_url : null}
          firstName={container.kind === "author" ? container.author.first_name : ""}
          lastName={container.kind === "author" ? container.author.last_name : ""}
          size={24}
        />
      )}
      {containerTitle(container)}
      {project && article.channel && (
        <span className={`font-normal ${channelClassName}`}>
          · {article.channel.name}
        </span>
      )}
    </Link>
  );
}

function Byline({
  article,
  className,
  nameClassName,
  initialsClassName,
}: {
  article: Article;
  className: string;
  nameClassName: string;
  initialsClassName: string;
}) {
  const t = useTranslations("articles.render");
  const publishedAt = article.published_at
    ? new Date(article.published_at)
    : null;
  const author =
    article.author && !article.author.is_system_user ? article.author : null;

  return (
    <div className={`inline-flex items-center gap-2.5 text-sm ${className}`}>
      {author && (
        <span
          className={`w-8 h-8 rounded-full grid place-items-center text-xs font-semibold shrink-0 ${initialsClassName}`}
        >
          {initials(getAuthorName(author))}
        </span>
      )}
      <span>
        {author && (
          <>
            <Link
              href={`/users/${author.id}`}
              className={`font-medium transition-colors ${nameClassName}`}
            >
              {getAuthorName(author)}
            </Link>
            {" · "}
          </>
        )}
        {publishedAt && (
          <time dateTime={publishedAt.toISOString()}>
            {formatDate(publishedAt)}
          </time>
        )}
        {publishedAt && " · "}
        {t("readTime", { minutes: readingMinutes(article.body) })}
      </span>
    </div>
  );
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}
