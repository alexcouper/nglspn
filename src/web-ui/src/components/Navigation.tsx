"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useAuth } from "@/contexts/auth";
import { buildLoginPath } from "@/lib/auth-routing";
import { NotificationsBell } from "./NotificationsBell";
import { UserMenu } from "./UserMenu";

export function Navigation() {
  const [menuOpen, setMenuOpen] = useState(false);
  const pathname = usePathname();
  const t = useTranslations("common.nav");
  const { isAuthenticated, isLoading, logout, user } = useAuth();
  const hasCompletedOnboarding = isAuthenticated && (!user || user.pending_onboarding_steps.length === 0);

  const isActive = (path: string) => {
    if (path === "/") return pathname === "/";
    return pathname.startsWith(path);
  };

  const linkClass = (path: string) =>
    `text-sm transition-colors duration-150 ${
      isActive(path)
        ? "text-white font-medium"
        : "text-slate-400 hover:text-white"
    }`;

  const mobileLinkClass = (path: string) =>
    `block py-3 text-base transition-colors duration-150 ${
      isActive(path)
        ? "text-foreground font-medium"
        : "text-slate-500 hover:text-foreground"
    }`;

  const closeMenu = () => setMenuOpen(false);
  const loginHref = buildLoginPath(pathname);
  const registerHref = pathname !== "/" ? `/register?next=${encodeURIComponent(pathname)}` : "/register";
  const guidesHref = pathname.startsWith("/is/guides") ? "/is/guides" : "/guides";

  return (
    <>
      <nav className="fixed top-0 left-0 right-0 z-50 bg-nav-bg border-b border-white/[0.08]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between">
          {/* Hamburger - mobile */}
          <button
            onClick={() => setMenuOpen(true)}
            className="md:hidden p-1.5 -ml-1.5 text-slate-400 hover:text-white transition-colors"
            aria-label={t("openMenu")}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>

          {/* Logo + Desktop nav */}
          <div className="hidden md:flex items-center gap-8">
            <Link href="/" className="text-white font-semibold text-sm tracking-tight mr-2">
              naglasúpan
            </Link>
            <Link href="/projects" className={linkClass("/projects")}>{t("projects")}</Link>
            <Link href="/competitions" className={linkClass("/competitions")}>{t("competitions")}</Link>
            <Link href={guidesHref} className={linkClass(guidesHref)}>{t("guides")}</Link>
          </div>

          {/* Mobile logo */}
          <Link href="/" className="md:hidden text-white font-semibold text-sm tracking-tight">
            naglasúpan
          </Link>

          {/* Desktop auth */}
          <div className="hidden md:flex items-center gap-6">
            {isAuthenticated && !hasCompletedOnboarding && pathname !== "/onboarding" && (
              <Link href="/onboarding" className={linkClass("/onboarding")}>{t("continueOnboarding")}</Link>
            )}
            {hasCompletedOnboarding && (
              <Link href="/my-projects" className={linkClass("/my-projects")}>{t("myProjects")}</Link>
            )}
            {isLoading ? (
              <span className="text-slate-600 text-sm">...</span>
            ) : isAuthenticated ? (
              <>
                {hasCompletedOnboarding && <NotificationsBell />}
                <UserMenu />
              </>
            ) : (
              <div className="flex items-center gap-3">
                <Link href={loginHref} className={linkClass("/login")}>{t("logIn")}</Link>
                <Link
                  href={registerHref}
                  className="text-sm font-medium bg-accent hover:bg-accent-hover text-white px-3.5 py-1.5 rounded-md transition-colors duration-150"
                >
                  {t("register")}
                </Link>
              </div>
            )}
          </div>

          {/* Mobile right-side: bell when authenticated, spacer otherwise */}
          <div className="md:hidden flex items-center justify-end w-8">
            {isAuthenticated && hasCompletedOnboarding && <NotificationsBell />}
          </div>
        </div>
      </nav>

      {/* Mobile overlay */}
      {menuOpen && (
        <div
          className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 md:hidden"
          onClick={closeMenu}
        />
      )}

      {/* Mobile slide-in */}
      <div
        className={`fixed top-0 left-0 bottom-0 w-72 bg-white z-50 transform transition-transform duration-200 ease-out md:hidden ${
          menuOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="p-5">
          <div className="flex items-center justify-between mb-6">
            <span className="font-semibold text-sm text-foreground tracking-tight">naglasúpan</span>
            <button
              onClick={closeMenu}
              className="p-1.5 text-slate-400 hover:text-foreground transition-colors"
              aria-label={t("closeMenu")}
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          <div className="space-y-0.5 border-b border-slate-100 pb-4 mb-4">
            <Link href="/projects" className={mobileLinkClass("/projects")} onClick={closeMenu}>{t("projects")}</Link>
            <Link href="/competitions" className={mobileLinkClass("/competitions")} onClick={closeMenu}>{t("competitions")}</Link>
            <Link href={guidesHref} className={mobileLinkClass(guidesHref)} onClick={closeMenu}>{t("guides")}</Link>
          </div>

          <div className="space-y-0.5">
            {isAuthenticated && !hasCompletedOnboarding && (
              <Link href="/onboarding" className={mobileLinkClass("/onboarding")} onClick={closeMenu}>{t("continueOnboarding")}</Link>
            )}
            {hasCompletedOnboarding && (
              <Link href="/my-projects" className={mobileLinkClass("/my-projects")} onClick={closeMenu}>{t("myProjects")}</Link>
            )}
            {isLoading ? (
              <span className="block py-3 text-base text-slate-400">...</span>
            ) : isAuthenticated ? (
              <>
                {hasCompletedOnboarding && (
                  <>
                    <Link href={`/users/${user?.id}`} className={mobileLinkClass(`/users/${user?.id}`)} onClick={closeMenu}>{t("profile")}</Link>
                    <Link href="/profile/settings" className={mobileLinkClass("/profile/settings")} onClick={closeMenu}>{t("settings")}</Link>
                    {user?.is_moderator && (
                      <Link href="/moderation" className={mobileLinkClass("/moderation")} onClick={closeMenu}>{t("moderation")}</Link>
                    )}
                  </>
                )}
                <div className="border-t border-slate-100 my-3" />
                <button
                  onClick={() => { logout(); closeMenu(); }}
                  className="block py-3 text-base text-slate-500 hover:text-foreground transition-colors"
                >
                  {t("logOut")}
                </button>
              </>
            ) : (
              <div className="pt-2 space-y-2">
                <Link
                  href={loginHref}
                  className="block w-full text-center py-2.5 text-sm font-medium text-foreground border border-slate-200 rounded-lg hover:bg-slate-50 transition-colors"
                  onClick={closeMenu}
                >
                  {t("logIn")}
                </Link>
                <Link
                  href={registerHref}
                  className="block w-full text-center py-2.5 text-sm font-medium bg-accent text-white rounded-lg hover:bg-accent-hover transition-colors"
                  onClick={closeMenu}
                >
                  {t("register")}
                </Link>
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
