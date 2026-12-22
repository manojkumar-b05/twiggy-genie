"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { House, ReceiptText, ShoppingBag, Sparkles, UserRound, UtensilsCrossed } from "lucide-react";
import { useSession } from "@/components/providers";
import { cx } from "@/components/ui";
import { loadLabel } from "@/lib/format";

const NAV = [
  { href: "/", label: "Home", icon: House },
  { href: "/restaurants", label: "Restaurants", icon: UtensilsCrossed },
  { href: "/chat", label: "Genie", icon: Sparkles },
  { href: "/cart", label: "Cart", icon: ShoppingBag },
  { href: "/orders", label: "Orders", icon: ReceiptText },
  { href: "/profile", label: "Profile", icon: UserRound },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(href + "/");
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname() || "/";
  const { profile, cartCount, token } = useSession();

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-40 border-b border-amber-900/10 bg-cream/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <Link href="/" className="group flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-2xl bg-espresso text-amber-300 shadow-[0_8px_18px_-8px_rgba(42,28,17,0.8)] transition group-hover:rotate-6">
              <Sparkles className="h-4.5 w-4.5" aria-hidden />
            </span>
            <span className="leading-tight">
              <span className="block font-display text-lg font-semibold tracking-tight text-espresso">Twiggy Genie</span>
              <span className="hidden text-[10px] font-semibold uppercase tracking-[0.2em] text-cocoa/60 sm:block">Good food, granted</span>
            </span>
          </Link>

          <nav className="hidden items-center gap-1 md:flex" aria-label="Main">
            {NAV.map((item) => {
              const active = isActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cx(
                    "relative rounded-full px-3.5 py-2 text-sm font-medium transition",
                    active ? "bg-espresso text-cream" : "text-cocoa hover:bg-cream-deep hover:text-espresso",
                  )}
                >
                  {item.label}
                  {item.href === "/cart" && cartCount > 0 ? (
                    <span className="ml-1.5 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-saffron px-1.5 text-[11px] font-bold text-white">
                      {cartCount}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            {token && profile ? (
              <Link
                href="/profile"
                className="hidden items-center gap-2 rounded-full border border-amber-900/10 bg-parchment/80 py-1.5 pl-2 pr-3 text-xs font-semibold text-espresso transition hover:border-amber-900/25 sm:inline-flex"
                title="Your taste profile"
              >
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-leaf/15 text-[11px] font-bold text-leaf">
                  {loadLabel(profile.diet).slice(0, 1)}
                </span>
                {profile.city}
              </Link>
            ) : (
              <Link href="/onboarding" className="btn-primary hidden !px-4 !py-2 text-xs sm:inline-flex">
                Get started
              </Link>
            )}
            <Link
              href="/cart"
              className="relative flex h-10 w-10 items-center justify-center rounded-full border border-amber-900/10 bg-parchment/80 text-espresso transition hover:border-amber-900/25 md:hidden"
              aria-label={`Cart (${cartCount} items)`}
            >
              <ShoppingBag className="h-4.5 w-4.5" aria-hidden />
              {cartCount > 0 ? (
                <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-saffron px-1 text-[10px] font-bold text-white">
                  {cartCount}
                </span>
              ) : null}
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-28 pt-6 sm:px-6 sm:pt-8 md:pb-14">{children}</main>

      <footer className="hidden border-t border-amber-900/10 bg-cream/60 py-5 md:block">
        <div className="mx-auto flex w-full max-w-6xl flex-col items-center justify-between gap-2 px-6 text-xs text-cocoa/70 sm:flex-row">
          <span>Twiggy Genie · AI food ordering for India · Prices in INR, taxes and fees included in totals.</span>
          <span>Order status follows a simulated lifecycle. No live GPS or rider integration.</span>
        </div>
      </footer>

      <nav
        className="fixed inset-x-0 bottom-0 z-40 border-t border-amber-900/10 bg-cream/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden"
        aria-label="Mobile"
      >
        <div className="grid grid-cols-6">
          {NAV.map((item) => {
            const active = isActive(pathname, item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cx(
                  "relative flex flex-col items-center gap-1 px-1 py-2.5 text-[10px] font-semibold transition",
                  active ? "text-espresso" : "text-cocoa/70",
                )}
              >
                <span className={cx("flex h-7 w-12 items-center justify-center rounded-full", active && "bg-espresso text-cream")}>
                  <Icon className="h-4 w-4" aria-hidden />
                </span>
                {item.label}
                {item.href === "/cart" && cartCount > 0 ? (
                  <span className="absolute right-2 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-saffron px-1 text-[9px] font-bold text-white">
                    {cartCount}
                  </span>
                ) : null}
              </Link>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
