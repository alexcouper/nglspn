"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

const PAGES = [
  { href: "/moderation", key: "queue" },
  { href: "/moderation/content", key: "content" },
  { href: "/moderation/users", key: "users" },
] as const;

// The header every moderation page shares: its title, and links between the
// pages.
export function ModerationHeader({
  title,
  subtitle,
}: {
  title: string;
  subtitle: string;
}) {
  const t = useTranslations("moderation.nav");
  const pathname = usePathname();
  return (
    <section className="bg-white border-b border-border pt-10 px-4 sm:px-6">
      <div className="max-w-3xl mx-auto">
        <h1 className="text-2xl sm:text-3xl font-semibold text-foreground tracking-tight">
          {title}
        </h1>
        <p className="text-muted-foreground text-sm mt-1">{subtitle}</p>
        <nav aria-label={t("label")} className="flex gap-1 mt-6">
          {PAGES.map(({ href, key }) => {
            const current = pathname === href;
            return (
              <Link
                key={href}
                href={href}
                aria-current={current ? "page" : undefined}
                className={`border-b-2 px-3 py-2 text-sm transition-colors ${
                  current
                    ? "border-accent font-medium text-foreground"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                {t(key)}
              </Link>
            );
          })}
        </nav>
      </div>
    </section>
  );
}
