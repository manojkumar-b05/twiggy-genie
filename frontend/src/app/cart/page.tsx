"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Clock, Minus, Plus, ShieldCheck, ShoppingBag, Trash2, UtensilsCrossed, Wallet } from "lucide-react";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { EmptyState, Notice, PageHeader, PriceRow, Spinner, VegMark, cx } from "@/components/ui";
import { api, errorCode, errorText } from "@/lib/api";
import { money } from "@/lib/format";
import type { Cart, CartItem, Preview } from "@/lib/types";

function CartPageInner() {
  const router = useRouter();
  const { token, refreshCart, setCartCount, refreshProfile, profile } = useSession();
  const [cart, setCart] = useState<Cart | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<{ code: string; message: string } | null>(null);
  const [checking, setChecking] = useState(false);
  const [clearing, setClearing] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    const c = await refreshCart();
    if (c) setCart(c);
    else setLoadError("Could not load your cart. Check that the backend is running and try again.");
    setLoading(false);
  }, [refreshCart]);

  useEffect(() => {
    void load();
  }, [load]);

  async function changeQuantity(item: CartItem, quantity: number) {
    if (!token) return;
    setBusyId(item.dish_id);
    setActionError(null);
    try {
      const res =
        quantity <= 0
          ? await api<{ ok: true; cart: Cart }>(`/api/cart/items/${item.dish_id}`, { method: "DELETE", token })
          : await api<{ ok: true; cart: Cart }>(`/api/cart/items/${item.dish_id}`, { method: "PATCH", token, body: { quantity } });
      setCart(res.cart);
      setCartCount(res.cart.item_count || 0);
    } catch (err) {
      setActionError({ code: errorCode(err), message: errorText(err) });
    } finally {
      setBusyId(null);
    }
  }

  async function clearCart() {
    if (!token) return;
    setClearing(true);
    setActionError(null);
    try {
      const res = await api<{ ok: true; cart: Cart }>("/api/cart", { method: "DELETE", token });
      setCart(res.cart);
      setCartCount(0);
    } catch (err) {
      setActionError({ code: errorCode(err), message: errorText(err) });
    } finally {
      setClearing(false);
    }
  }

  async function reviewOrder() {
    if (!token) return;
    setChecking(true);
    setActionError(null);
    try {
      const preview = await api<Preview>("/api/orders/preview", { method: "POST", token, body: {} });
      try {
        window.sessionStorage.setItem("twiggy_preview", JSON.stringify(preview));
      } catch {
        /* storage optional */
      }
      router.push("/orders/preview");
    } catch (err) {
      const code = errorCode(err);
      setActionError({ code, message: errorText(err) });
      if (["ALLERGEN_CONFLICT", "DIETARY_RESTRICTION", "RESTAURANT_CLOSED"].includes(code)) void refreshProfile();
    } finally {
      setChecking(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading your cart…
      </div>
    );
  }
  if (loadError) {
    return (
      <div className="mx-auto max-w-xl">
        <Notice tone="error" title="Cart unavailable">
          {loadError}
        </Notice>
        <button type="button" className="btn-primary mt-4 !px-4 !py-2.5 text-xs" onClick={() => void load()}>
          Try again
        </button>
      </div>
    );
  }
  if (!cart || cart.empty) {
    return (
      <EmptyState
        icon={<ShoppingBag className="h-6 w-6" />}
        title="Your cart is empty"
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Link href="/restaurants" className="btn-accent !px-5 !py-3 text-sm">
              <UtensilsCrossed className="h-4 w-4" aria-hidden /> Find a restaurant
            </Link>
            <Link href="/chat" className="btn-ghost !px-5 !py-2.5 text-sm">
              Ask Genie what to eat
            </Link>
          </div>
        }
      >
        Add dishes from an open restaurant&rsquo;s menu, or tell Genie what you crave and it will build the cart with you.
      </EmptyState>
    );
  }

  const r = cart.restaurant;
  const budget = cart.budget;
  const cap = budget.effective_cap;
  const overBudget = budget.within_budget === false;
  const pct = cap ? Math.min(100, Math.round((cart.total / cap) * 100)) : 0;

  return (
    <div>
      <PageHeader
        eyebrow="Your cart"
        title="Almost there"
        subtitle={
          r ? (
            <>
              Ordering from{" "}
              <Link href={`/restaurants/${r.id}/menu`} className="font-semibold text-espresso underline decoration-amber-300 underline-offset-2">
                {r.name}
              </Link>{" "}
              · {r.cuisine} · {r.city}
            </>
          ) : undefined
        }
        actions={
          <>
            <button type="button" className="btn-ghost !px-4 !py-2 text-xs" onClick={() => void clearCart()} disabled={clearing || busyId !== null}>
              {clearing ? <Spinner /> : <Trash2 className="h-3.5 w-3.5" aria-hidden />} Clear cart
            </button>
          </>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-3">
          {!r?.orderable ? (
            <Notice tone="error" title="This restaurant is not accepting orders">
              {r?.name} is closed right now. You can keep your items, but preview and placement are blocked until it reopens ({r?.open_hours}).
            </Notice>
          ) : null}

          {cart.warnings.length > 0 ? (
            <Notice tone="warning" title="Please check your cart">
              <ul className="list-disc space-y-1 pl-4">
                {cart.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </Notice>
          ) : null}

          {actionError ? (
            <Notice tone="error" title="That change was not made">
              {actionError.message}
              {actionError.code === "BUDGET_EXCEEDED" ? (
                <span className="mt-1 block">
                  <Link href="/profile" className="font-semibold underline">
                    Change your budget in Profile
                  </Link>{" "}
                  or remove an item.
                </span>
              ) : null}
            </Notice>
          ) : null}

          <div className="card divide-y divide-amber-900/10 overflow-hidden">
            {cart.items.map((item) => (
              <div key={item.dish_id} className={cx("flex flex-col gap-3 p-4 sm:flex-row sm:items-center", !item.compatible && "bg-red-50/50")}>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start gap-2.5">
                    <VegMark vegType={item.veg_type} className="mt-1" />
                    <div className="min-w-0">
                      <p className="font-semibold text-espresso">{item.name}</p>
                      <p className="mt-0.5 text-xs text-cocoa">
                        {money(item.unit_price)} each · {item.prep_minutes} min prep · rating {item.rating.toFixed(1)}
                        {item.jain_friendly ? " · Jain-friendly" : ""}
                      </p>
                      {!item.compatible ? (
                        <p className="mt-1 text-xs font-medium text-red-700">Not for your profile now: {item.incompatibility_reasons.join("; ")}</p>
                      ) : null}
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 sm:justify-end">
                  <div className="inline-flex items-center rounded-full border border-amber-900/15 bg-parchment">
                    <button
                      type="button"
                      className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-full text-espresso transition hover:bg-cream-deep disabled:opacity-40"
                      onClick={() => void changeQuantity(item, item.quantity - 1)}
                      disabled={busyId === item.dish_id}
                      aria-label={`Decrease quantity of ${item.name}`}
                    >
                      <Minus className="h-4 w-4" aria-hidden />
                    </button>
                    <span className="w-7 text-center text-sm font-bold tabular-nums" aria-live="polite">
                      {busyId === item.dish_id ? <Spinner className="mx-auto h-3.5 w-3.5" /> : item.quantity}
                    </span>
                    <button
                      type="button"
                      className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-full text-espresso transition hover:bg-cream-deep disabled:opacity-40"
                      onClick={() => void changeQuantity(item, item.quantity + 1)}
                      disabled={busyId === item.dish_id || item.quantity >= 20}
                      aria-label={`Increase quantity of ${item.name}`}
                    >
                      <Plus className="h-4 w-4" aria-hidden />
                    </button>
                  </div>
                  <span className="w-24 text-right font-semibold tabular-nums text-espresso">{money(item.line_total)}</span>
                  <button
                    type="button"
                    className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-full text-cocoa/60 transition hover:bg-red-50 hover:text-red-700 disabled:opacity-40"
                    onClick={() => void changeQuantity(item, 0)}
                    disabled={busyId === item.dish_id}
                    aria-label={`Remove ${item.name} from cart`}
                    title="Remove item"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <Link href={r ? `/restaurants/${r.id}/menu` : "/restaurants"} className="btn-ghost !px-4 !py-2.5 text-xs">
              <Plus className="h-3.5 w-3.5" aria-hidden /> Add more dishes
            </Link>
            <p className="text-xs text-cocoa/70">One order comes from one restaurant. Quantities are capped at 20 per dish.</p>
          </div>
        </div>

        {/* Summary */}
        <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
          <div className="card p-5">
            <h2 className="font-display text-xl font-semibold text-espresso">Bill summary</h2>
            <div className="mt-3">
              <PriceRow label={`Subtotal (${cart.item_count} item${cart.item_count === 1 ? "" : "s"})`} value={money(cart.subtotal)} />
              <PriceRow label="Delivery fee" value={money(cart.delivery_fee)} />
              <PriceRow label="Tax (5%)" value={money(cart.tax)} />
              <div className="my-2 border-t border-dashed border-amber-900/20" />
              <PriceRow label="Total" value={money(cart.total)} strong />
            </div>

            {cart.eta_minutes !== null && cart.eta_breakdown ? (
              <div className="mt-4 rounded-2xl bg-cream/70 p-3 text-xs text-cocoa">
                <p className="flex items-center gap-1.5 font-semibold text-espresso">
                  <Clock className="h-3.5 w-3.5 text-saffron" aria-hidden /> Estimated delivery: {cart.eta_minutes} min
                </p>
                <p className="mt-1">
                  {cart.eta_breakdown.prep_minutes} min kitchen prep + {cart.eta_breakdown.travel_minutes} min travel ({cart.eta_breakdown.distance_km} km at{" "}
                  {cart.eta_breakdown.avg_speed_kmh} km/h)
                </p>
              </div>
            ) : null}

            {cap !== null ? (
              <div className="mt-4 rounded-2xl bg-cream/70 p-3">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-espresso">
                    <Wallet className="h-3.5 w-3.5 text-saffron" aria-hidden /> Budget cap {money(cap)}
                  </span>
                  <span className={cx("font-semibold tabular-nums", overBudget ? "text-red-700" : "text-emerald-700")}>
                    {overBudget ? `${money(Math.abs(budget.remaining ?? 0))} over` : `${money(budget.remaining ?? 0)} left`}
                  </span>
                </div>
                <div className="mt-2 h-2 overflow-hidden rounded-full bg-amber-900/10">
                  <div className={cx("h-full rounded-full transition-all", overBudget ? "bg-red-500" : "bg-emerald-500")} style={{ width: `${pct}%` }} />
                </div>
                <p className="mt-1.5 text-[11px] text-cocoa/75">
                  {budget.max_total !== null && budget.profile_budget !== null && budget.max_total < budget.profile_budget
                    ? "The lower of your profile budget and the limit you asked for applies."
                    : "Your profile budget is a hard cap. It is never raised automatically."}
                </p>
              </div>
            ) : null}

            {actionError ? (
              <div className="mt-3">
                <Notice tone="error">{actionError.message}</Notice>
              </div>
            ) : null}

            <button type="button" className="btn-accent mt-4 w-full !py-3.5" onClick={() => void reviewOrder()} disabled={checking || !r?.orderable}>
              {checking ? <Spinner /> : <ShieldCheck className="h-4 w-4" aria-hidden />} Review &amp; confirm order
              <ArrowRight className="h-4 w-4" aria-hidden />
            </button>
            <p className="mt-2 text-center text-[11px] leading-relaxed text-cocoa/70">
              Next you will see a full preview with a confirmation code that is valid for 5 minutes. Nothing is ordered until you confirm.
            </p>
          </div>

          {profile ? (
            <div className="card-soft p-4 text-xs text-cocoa">
              <p className="font-semibold text-espresso">Your profile</p>
              <p className="mt-1">
                {profile.diet_label || profile.diet}
                {profile.allergens.length ? ` · avoiding ${profile.allergen_labels?.join(", ") || profile.allergens.join(", ")}` : " · no allergens"}
                {" · "}
                budget {profile.budget !== null ? money(profile.budget) : "not set"}
              </p>
              <Link href="/profile" className="mt-1 inline-block font-semibold text-saffron underline-offset-2 hover:underline">
                Edit profile
              </Link>
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  );
}

export default function CartPage() {
  return (
    <SessionGate>
      <CartPageInner />
    </SessionGate>
  );
}
