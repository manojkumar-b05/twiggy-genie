"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Ban, Check, CircleCheck, Clock, Leaf, MapPin, Search, ShieldCheck, ShoppingBag, Sparkles, Timer, UtensilsCrossed } from "lucide-react";
import { useSession } from "@/components/providers";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import type { Meta } from "@/lib/types";

const FEATURES = [
  {
    icon: Leaf,
    title: "Diet-first, not diet-suggested",
    body: "Vegetarian, Jain, eggetarian or non-vegetarian, plus seven allergens. The server checks every dish at add-to-cart, preview and placement, so a wrong item cannot slip through.",
  },
  {
    icon: ShieldCheck,
    title: "Confirmed twice, placed once",
    body: "Every order needs a single-use confirmation code bound to you and your exact cart. Orders above ₹2,000 need a second explicit confirmation.",
  },
  {
    icon: Sparkles,
    title: "One Genie, eight real tools",
    body: "Genie plans with the same eight authenticated MCP tools that external MCP clients use: search, menu, cart, preview, place, track, cancel.",
  },
  {
    icon: Timer,
    title: "Honest ETAs and budgets",
    body: "ETAs combine prep time with travel distance from the restaurant to you. Your budget is a hard cap and is never raised without your say-so.",
  },
];

const STEPS = [
  { n: "01", title: "Tell us how you eat", body: "Pick your diet, city, allergens and an optional budget. It takes ten seconds and you can change it any time." },
  { n: "02", title: "Ask Genie, or browse", body: "Chat naturally (“Jain lunch in Mumbai under ₹300”) or explore open restaurants and filter menus to dishes that suit you." },
  { n: "03", title: "Review the preview", body: "See the full breakdown — items, delivery fee, tax, total, ETA — with a confirmation code that expires in five minutes." },
  { n: "04", title: "Confirm, track, relax", body: "Place the order with an explicit confirmation, follow the live status steps, and cancel while the order is still cancellable." },
];

export default function LandingPage() {
  const { token, profile, ready } = useSession();
  const [meta, setMeta] = useState<Meta | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<Meta>("/api/meta")
      .then((m) => {
        if (!cancelled) setMeta(m);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const aiOff = meta && !meta.features.ai_configured;

  return (
    <div className="space-y-16 pb-6 sm:space-y-24">
      {/* Hero */}
      <section className="grid items-center gap-10 lg:grid-cols-[1.05fr_0.95fr]">
        <div className="rise">
          <p className="eyebrow mb-4 inline-flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-saffron" /> AI food ordering for India
          </p>
          <h1 className="font-display text-5xl font-semibold leading-[1.02] tracking-tight text-espresso sm:text-6xl">
            Good food,
            <br />
            <span className="italic text-saffron">granted.</span>
          </h1>
          <p className="mt-5 max-w-xl text-base leading-relaxed text-cocoa sm:text-lg">
            Twiggy Genie is a warm, precise food-ordering assistant. Tell it what you crave, your diet and your budget — it
            finds open restaurants, checks every dish against your profile and walks you to a confirmed order.
          </p>
          <div className="mt-7 flex flex-wrap items-center gap-3">
            <Link href="/chat" className="btn-accent !px-6 !py-3.5 text-sm">
              <Sparkles className="h-4 w-4" aria-hidden /> Talk to Genie <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
            <Link href="/restaurants" className="btn-ghost !px-5 !py-3.5 text-sm">
              <UtensilsCrossed className="h-4 w-4" aria-hidden /> Browse restaurants
            </Link>
          </div>
          <p className="mt-4 text-xs text-cocoa/70">
            {ready && token && profile
              ? `You are set up as ${profile.diet_label || profile.diet} in ${profile.city}.`
              : "No sign-up needed — a quick taste profile creates a private guest session."}
          </p>
        </div>

        {/* Decorative sample of the confirmation experience */}
        <div className="relative">
          <div className="absolute -left-6 -top-6 h-28 w-28 rounded-full bg-amber-300/30 blur-2xl" aria-hidden />
          <div className="absolute -bottom-8 -right-4 h-36 w-36 rounded-full bg-emerald-300/25 blur-2xl" aria-hidden />
          <div className="card relative rotate-[0.6deg] p-5 sm:p-6">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-900">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-espresso text-amber-300">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden />
                </span>
                Genie preview
              </span>
              <span className="chip bg-amber-100 text-amber-900">
                <Clock className="h-3 w-3" aria-hidden /> 4:58 left
              </span>
            </div>

            <p className="mt-4 rounded-2xl rounded-tl-md bg-cream px-4 py-3 text-sm leading-relaxed text-espresso">
              &ldquo;Two masala dosas from a place that delivers in about 30 minutes — I&rsquo;m vegetarian and allergic to peanuts.&rdquo;
            </p>

            <div className="mt-4 rounded-2xl border border-amber-900/10 bg-white/70 p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-display text-lg font-semibold text-espresso">Masala Junction 18</p>
                  <p className="text-xs text-cocoa">South Indian · Chennai · rating 4.6</p>
                </div>
                <div className="text-right">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">ETA</p>
                  <p className="font-display text-lg font-semibold text-espresso">34 min</p>
                </div>
              </div>
              <ul className="mt-3 space-y-2 border-t border-amber-900/10 pt-3 text-sm">
                <li className="flex items-center justify-between gap-3">
                  <span className="flex items-center gap-2 text-espresso">
                    <span className="h-3.5 w-3.5 rounded-[4px] border-[1.5px] border-emerald-600 p-[2px]">
                      <span className="block h-full w-full rounded-full bg-emerald-600" />
                    </span>
                    Masala Dosa <span className="text-xs text-cocoa">× 2</span>
                  </span>
                  <span className="tabular-nums text-espresso">₹338.00</span>
                </li>
              </ul>
              <div className="mt-3 space-y-1 border-t border-amber-900/10 pt-3 text-sm text-cocoa">
                <div className="flex justify-between">
                  <span>Subtotal</span>
                  <span className="tabular-nums">₹338.00</span>
                </div>
                <div className="flex justify-between">
                  <span>Delivery fee + tax</span>
                  <span className="tabular-nums">₹45.90</span>
                </div>
                <div className="flex justify-between pt-1 text-base font-semibold text-espresso">
                  <span>Total</span>
                  <span className="font-display text-lg tabular-nums">₹383.90</span>
                </div>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-2 text-[11px] text-cocoa/80">
              <span className="chip bg-emerald-50 text-emerald-800">
                <Check className="h-3 w-3" aria-hidden /> Peanut-free
              </span>
              <span className="chip bg-emerald-50 text-emerald-800">
                <Check className="h-3 w-3" aria-hidden /> Vegetarian
              </span>
              <span className="chip bg-cream-deep text-cocoa">
                <Ban className="h-3 w-3" aria-hidden /> Closed kitchens hidden
              </span>
            </div>
            <p className="mt-4 text-center text-[11px] text-cocoa/60">Illustrative example of a preview card in the Genie chat.</p>
          </div>
        </div>
      </section>

      {aiOff ? (
        <section>
          <Notice tone="info" title="Genie AI is not configured on this backend yet">
            {meta?.features.ai_provider ? `Provider: ${meta.features.ai_provider}. ` : ""}
            Add <code className="rounded bg-white/70 px-1 py-0.5 font-mono text-xs">LLM_API_KEY</code> (and optionally{" "}
            <code className="rounded bg-white/70 px-1 py-0.5 font-mono text-xs">LLM_MODEL</code>) to{" "}
            <code className="rounded bg-white/70 px-1 py-0.5 font-mono text-xs">backend/.env</code> and restart the API to switch chat on.
            Restaurant browsing, the cart, previews and order placement all work without it.
          </Notice>
        </section>
      ) : null}

      {/* What it looks for */}
      {meta ? (
        <section className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-3xl border border-amber-900/10 bg-parchment/70 px-5 py-4 text-sm text-cocoa">
          <span className="inline-flex items-center gap-2 font-semibold text-espresso">
            <MapPin className="h-4 w-4 text-saffron" aria-hidden /> {meta.cities.length} cities
          </span>
          <span className="inline-flex items-center gap-2 font-semibold text-espresso">
            <UtensilsCrossed className="h-4 w-4 text-saffron" aria-hidden /> {meta.cuisines.length} cuisines
          </span>
          <span className="inline-flex items-center gap-2 font-semibold text-espresso">
            <Leaf className="h-4 w-4 text-saffron" aria-hidden />
            {meta.diets.map((d) => d.label).join(" · ")}
          </span>
          <span className="inline-flex items-center gap-2 font-semibold text-espresso">
            <ShieldCheck className="h-4 w-4 text-saffron" aria-hidden /> {meta.allergens.length} allergens tracked
          </span>
          <span className="ml-auto text-xs text-cocoa/70">Totals include a flat {`₹${meta.pricing.delivery_fee}`} delivery fee and 5% tax.</span>
        </section>
      ) : null}

      {/* Features */}
      <section>
        <div className="mb-7 max-w-2xl">
          <p className="eyebrow mb-2">Why Twiggy is different</p>
          <h2 className="font-display text-3xl font-semibold tracking-tight text-espresso sm:text-4xl">A friendly face on strict rules.</h2>
          <p className="mt-3 text-sm leading-relaxed text-cocoa sm:text-base">
            The assistant is warm; the guardrails are not negotiable. Dietary needs, allergens, budgets and confirmations are enforced
            by the backend — not by prompt wording — so they hold even when a model is persuaded otherwise.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {FEATURES.map((f) => {
            const Icon = f.icon;
            return (
              <div key={f.title} className="card p-6">
                <span className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl bg-amber-100 text-saffron">
                  <Icon className="h-5 w-5" aria-hidden />
                </span>
                <h3 className="font-display text-xl font-semibold text-espresso">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-cocoa">{f.body}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* How it works */}
      <section>
        <div className="mb-7 max-w-2xl">
          <p className="eyebrow mb-2">How it works</p>
          <h2 className="font-display text-3xl font-semibold tracking-tight text-espresso sm:text-4xl">From craving to doorstep in four calm steps.</h2>
        </div>
        <div className="grid gap-4 md:grid-cols-4">
          {STEPS.map((s) => (
            <div key={s.n} className="card-soft p-5">
              <span className="font-display text-2xl font-semibold text-saffron/80">{s.n}</span>
              <h3 className="mt-2 font-display text-lg font-semibold text-espresso">{s.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-cocoa">{s.body}</p>
            </div>
          ))}
        </div>
      </section>

      {/* CTA */}
      <section className="relative overflow-hidden rounded-[2rem] bg-espresso px-6 py-10 text-cream sm:px-10 sm:py-12">
        <div className="absolute -right-10 -top-16 h-56 w-56 rounded-full bg-saffron/25 blur-3xl" aria-hidden />
        <div className="absolute -bottom-20 left-1/3 h-56 w-56 rounded-full bg-leaf/30 blur-3xl" aria-hidden />
        <div className="relative flex flex-col items-start justify-between gap-6 sm:flex-row sm:items-center">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-amber-300">Hungry already?</p>
            <h2 className="mt-2 font-display text-3xl font-semibold tracking-tight sm:text-4xl">Let Genie handle dinner tonight.</h2>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-cream/75">
              Ask for something spicy under ₹300, a Jain thali, or a biryani for two. Genie checks every detail before you confirm.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Link href="/onboarding" className="btn-accent !px-6 !py-3.5 text-sm">
              <Search className="h-4 w-4" aria-hidden /> Set up my taste profile
            </Link>
            <Link href="/chat" className="inline-flex items-center gap-2 rounded-full border border-cream/25 px-5 py-3.5 text-sm font-semibold text-cream transition hover:bg-cream/10">
              <ShoppingBag className="h-4 w-4" aria-hidden /> Open Genie
            </Link>
          </div>
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-3">
        {[
          { icon: CircleCheck, title: "8 MCP tools, 1 bearer token", body: "The remote MCP server at /mcp speaks Streamable HTTP and authenticates every request." },
          { icon: ShieldCheck, title: "Untrusted text stays data", body: "Restaurant descriptions are scanned and stripped of injected instructions before they reach anyone." },
          { icon: Clock, title: "Five-minute confirmations", body: "Codes expire, are single-use, and die the moment your cart changes." },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <div key={item.title} className="card-soft flex items-start gap-3 p-4">
              <Icon className="mt-0.5 h-5 w-5 shrink-0 text-saffron" aria-hidden />
              <div>
                <p className="text-sm font-semibold text-espresso">{item.title}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-cocoa">{item.body}</p>
              </div>
            </div>
          );
        })}
      </section>
    </div>
  );
}
