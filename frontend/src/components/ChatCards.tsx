"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Ban, Check, CircleCheck, CircleX, Clock, MapPin, PartyPopper, ReceiptText, ShieldCheck, ShoppingBag } from "lucide-react";
import { DishRow } from "@/components/DishRow";
import { useSession } from "@/components/providers";
import { RestaurantCard } from "@/components/RestaurantCard";
import { Notice, PriceRow, Spinner, StatusPill, Tag, VegMark, cx } from "@/components/ui";
import { api, errorCode, errorText } from "@/lib/api";
import { allergenLabel, money, statusTone } from "@/lib/format";
import { ORDER_STEPS, placeOrder } from "@/lib/orders";
import type { Card, Cart, Dish, Order, Preview, Restaurant, TraceStep } from "@/lib/types";

function useSecondsLeft(iso: string | undefined | null): number | null {
  const [left, setLeft] = useState<number | null>(null);
  useEffect(() => {
    if (!iso) {
      setLeft(null);
      return;
    }
    const target = new Date(iso).getTime();
    if (Number.isNaN(target)) {
      setLeft(null);
      return;
    }
    const tick = () => setLeft(Math.max(0, Math.floor((target - Date.now()) / 1000)));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [iso]);
  return left;
}

function mmss(total: number): string {
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

/* ------------------------------------------------------------------ */
/* Tool trace                                                          */
/* ------------------------------------------------------------------ */
export function ToolTrace({ trace, live }: { trace: TraceStep[]; live?: boolean }) {
  if (!trace.length) return null;
  const failed = trace.filter((t) => !t.ok).length;
  return (
    <details className="group mt-2 rounded-2xl border border-amber-900/10 bg-cream/70 px-3 py-2 text-xs text-cocoa" open={live && failed > 0}>
      <summary className="flex cursor-pointer list-none items-center gap-2 font-medium select-none">
        <span className={cx("flex h-5 w-5 items-center justify-center rounded-full", failed ? "bg-red-100 text-red-700" : "bg-emerald-100 text-emerald-700")}>
          {failed ? <CircleX className="h-3 w-3" aria-hidden /> : <Check className="h-3 w-3" aria-hidden />}
        </span>
        {trace.length} MCP tool call{trace.length === 1 ? "" : "s"}
        {failed ? <span className="text-red-700">· {failed} blocked</span> : null}
        <span className="ml-auto text-[10px] font-semibold uppercase tracking-wider text-cocoa/50 group-open:hidden">Show</span>
        <span className="ml-auto hidden text-[10px] font-semibold uppercase tracking-wider text-cocoa/50 group-open:inline">Hide</span>
      </summary>
      <ul className="mt-2 space-y-1.5 border-t border-amber-900/10 pt-2">
        {trace.map((step, idx) => (
          <li key={idx} className="flex items-start gap-2">
            <span className={cx("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", step.ok ? "bg-emerald-500" : "bg-red-500")} />
            <div className="min-w-0 flex-1">
              <code className="font-semibold text-espresso">{step.name}</code>
              <span className="ml-1.5 text-cocoa/70">{step.summary}</span>
            </div>
            <span className="shrink-0 tabular-nums text-cocoa/50">{step.duration_ms} ms</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

/* ------------------------------------------------------------------ */
/* Restaurants + menu                                                  */
/* ------------------------------------------------------------------ */
function RestaurantsCard({ data }: { data: { restaurants: Restaurant[]; total_matched?: number; hidden_closed_count?: number } }) {
  const list = data.restaurants || [];
  if (!list.length) return null;
  return (
    <div className="rounded-2xl border border-amber-900/10 bg-cream/50 p-3">
      <div className="mb-2 flex items-center justify-between px-1 text-[11px] font-semibold uppercase tracking-wider text-cocoa/60">
        <span>
          {data.total_matched ?? list.length} matching restaurant{(data.total_matched ?? list.length) === 1 ? "" : "s"}
        </span>
        {data.hidden_closed_count ? <span>{data.hidden_closed_count} closed hidden</span> : null}
      </div>
      <div className="grid gap-2.5 sm:grid-cols-2">
        {list.slice(0, 4).map((r) => (
          <RestaurantCard key={r.id} restaurant={r} compact />
        ))}
      </div>
    </div>
  );
}

function MenuCard({ data }: { data: { restaurant: Restaurant; dishes: Dish[]; compatible_count?: number; total_dishes?: number; shown_compatible?: number } }) {
  const { token, setCartCount, refreshCart } = useSession();
  const restaurant = data.restaurant;
  const dishes = data.dishes || [];
  const [qtys, setQtys] = useState<Record<string, number>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const cart = await refreshCart();
      if (cancelled || !cart || cart.restaurant?.id !== restaurant.id) return;
      const next: Record<string, number> = {};
      for (const item of cart.items) next[item.dish_id] = item.quantity;
      setQtys(next);
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshCart, restaurant.id]);

  async function setQuantity(dish: Dish, quantity: number) {
    if (!token) return;
    setBusyId(dish.id);
    setError(null);
    try {
      const res =
        quantity <= 0
          ? await api<{ ok: true; cart: Cart }>(`/api/cart/items/${dish.id}`, { method: "DELETE", token })
          : qtys[dish.id]
            ? await api<{ ok: true; cart: Cart }>(`/api/cart/items/${dish.id}`, { method: "PATCH", token, body: { quantity } })
            : await api<{ ok: true; cart: Cart }>("/api/cart/items", {
                method: "POST",
                token,
                body: { restaurant_id: restaurant.id, dish_id: dish.id, quantity },
              });
      const next: Record<string, number> = {};
      if (res.cart.restaurant?.id === restaurant.id) {
        for (const item of res.cart.items) next[item.dish_id] = item.quantity;
      }
      setQtys(next);
      setCartCount(res.cart.item_count || 0);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="rounded-2xl border border-amber-900/10 bg-cream/50 p-3">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 px-1">
        <div className="min-w-0">
          <Link href={`/restaurants/${restaurant.id}/menu`} className="font-display text-lg font-semibold text-espresso hover:text-saffron">
            {restaurant.name}
          </Link>
          <p className="text-xs text-cocoa">
            {restaurant.cuisine} · {restaurant.city} · {data.compatible_count ?? dishes.length} of {data.total_dishes ?? dishes.length} dishes suit you
          </p>
        </div>
        {!restaurant.orderable ? <StatusPill label="Closed" tone="red" /> : null}
      </div>
      {error ? <Notice tone="error" className="mb-2.5">{error}</Notice> : null}
      {!restaurant.orderable ? (
        <Notice tone="warning" className="mb-2.5">This restaurant is closed right now and cannot take orders.</Notice>
      ) : null}
      <div className="space-y-2">
        {dishes.map((dish) => (
          <DishRow
            key={dish.id}
            dish={dish}
            quantity={qtys[dish.id] || 0}
            busy={busyId === dish.id}
            disabled={!restaurant.orderable}
            onAdd={(d) => setQuantity(d, 1)}
            onSetQuantity={(d, q) => setQuantity(d, q)}
          />
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 px-1">
        <Link href={`/restaurants/${restaurant.id}/menu`} className="btn-ghost !px-3.5 !py-2 text-xs">
          Full menu <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
        <Link href="/cart" className="btn-ghost !px-3.5 !py-2 text-xs">
          <ShoppingBag className="h-3.5 w-3.5" aria-hidden /> View cart
        </Link>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Cart (mini)                                                         */
/* ------------------------------------------------------------------ */
function CartMiniCard({ cart }: { cart: Cart }) {
  if (cart.empty) {
    return <Notice tone="info">Your cart is empty. Tell Genie what you feel like eating and it will find dishes for you.</Notice>;
  }
  return (
    <div className="rounded-2xl border border-amber-900/10 bg-cream/50 p-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-cocoa/60">Your cart</p>
          <p className="truncate font-display text-lg font-semibold text-espresso">{cart.restaurant?.name || "Cart"}</p>
          <p className="text-xs text-cocoa">
            {cart.restaurant?.cuisine} · {cart.restaurant?.city}
          </p>
        </div>
        {cart.eta_minutes !== null ? (
          <span className="chip bg-amber-100 text-amber-900">
            <Clock className="h-3 w-3" aria-hidden /> {cart.eta_minutes} min
          </span>
        ) : null}
      </div>
      <ul className="divide-y divide-amber-900/10">
        {cart.items.map((item) => (
          <li key={item.dish_id} className="flex items-center justify-between gap-3 py-2 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              <VegMark vegType={item.veg_type} />
              <span className="truncate text-espresso">{item.name}</span>
              <span className="shrink-0 text-xs text-cocoa">× {item.quantity}</span>
            </span>
            <span className="shrink-0 font-medium tabular-nums text-espresso">{money(item.line_total)}</span>
          </li>
        ))}
      </ul>
      <div className="mt-2 border-t border-amber-900/10 pt-2">
        <PriceRow label="Subtotal" value={money(cart.subtotal)} />
        <PriceRow label="Delivery fee" value={money(cart.delivery_fee)} />
        <PriceRow label={`Tax (${Math.round((cart.tax / Math.max(cart.subtotal, 1)) * 100)}%)`} value={money(cart.tax)} />
        <PriceRow label="Total" value={money(cart.total)} strong />
      </div>
      {cart.warnings.length > 0 ? (
        <Notice tone="warning" className="mt-2">
          <ul className="list-disc space-y-0.5 pl-4">
            {cart.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </Notice>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-2">
        <Link href="/cart" className="btn-ghost !px-3.5 !py-2 text-xs">
          Edit cart
        </Link>
        <Link href="/orders/preview" className="btn-accent !px-3.5 !py-2 text-xs">
          Review &amp; confirm order <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </div>
      <p className="mt-2 text-[11px] text-cocoa/70">Or type &ldquo;yes, confirm&rdquo; in the chat after Genie shows a preview.</p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Order confirmed / tracking (shared by chat + pages)                 */
/* ------------------------------------------------------------------ */
export function OrderConfirmedCard({ order, fresh }: { order: Order; fresh?: boolean }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-emerald-200 bg-gradient-to-br from-emerald-50 via-parchment to-amber-50/60 p-5">
      <div className="flex items-start gap-3">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-emerald-600 text-white shadow-[0_10px_20px_-10px_rgba(5,150,105,0.9)]">
          {fresh ? <PartyPopper className="h-5 w-5" aria-hidden /> : <CircleCheck className="h-5 w-5" aria-hidden />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-display text-xl font-semibold text-espresso">{fresh ? "Order placed — bon appétit!" : "Order placed"}</h3>
            <StatusPill label={order.status_label} tone={statusTone(order.status)} />
          </div>
          <p className="mt-1 text-sm text-cocoa">
            <span className="font-mono font-semibold text-espresso">{order.id}</span> · {order.restaurant?.name} · {order.item_count} item{order.item_count === 1 ? "" : "s"}
          </p>
          <div className="mt-3 grid gap-2 sm:grid-cols-3">
            <div className="rounded-xl bg-white/70 px-3 py-2">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Total paid</p>
              <p className="font-display text-lg font-semibold text-espresso">{money(order.total)}</p>
            </div>
            <div className="rounded-xl bg-white/70 px-3 py-2">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">ETA</p>
              <p className="font-display text-lg font-semibold text-espresso">{order.eta_minutes} min</p>
            </div>
            <div className="rounded-xl bg-white/70 px-3 py-2">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Deliver to</p>
              <p className="truncate text-sm font-medium text-espresso" title={order.delivery_address}>
                {order.delivery_address}
              </p>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Link href={`/orders/${order.id}/track`} className="btn-primary !px-4 !py-2.5 text-xs">
              Track order <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </Link>
            <Link href="/orders" className="btn-ghost !px-4 !py-2 text-xs">
              <ReceiptText className="h-3.5 w-3.5" aria-hidden /> All orders
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

export function TrackingCard({ order }: { order: Order }) {
  return (
    <div className="rounded-2xl border border-amber-900/10 bg-cream/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-cocoa/60">Order {order.id}</p>
          <p className="font-display text-lg font-semibold text-espresso">{order.restaurant?.name}</p>
        </div>
        <StatusPill label={order.status_label} tone={statusTone(order.status)} />
      </div>
      {order.status !== "cancelled" ? (
        <>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-amber-900/10">
            <div className="h-full rounded-full bg-gradient-to-r from-amber-400 to-saffron transition-all" style={{ width: `${order.progress_percent}%` }} />
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-cocoa">
            <span className="inline-flex items-center gap-1.5">
              <MapPin className="h-3.5 w-3.5 text-saffron" aria-hidden /> {order.delivery_address}
            </span>
            {order.remaining_minutes !== null ? (
              <span className="font-semibold text-espresso">
                {order.status === "delivered" ? "Delivered" : `~${order.remaining_minutes} min remaining`}
              </span>
            ) : null}
          </div>
          <ol className="mt-3 grid grid-cols-6 gap-1">
            {ORDER_STEPS.map((step) => {
              const st = order.tracking.stages.find((s) => s.status === step.status);
              return (
                <li key={step.status} className="flex flex-col items-center gap-1 text-center">
                  <span className={cx("h-2.5 w-2.5 rounded-full", st?.reached ? "bg-saffron" : "bg-amber-900/15", st?.current && "ring-4 ring-amber-300/50")} />
                  <span className={cx("text-[9px] font-semibold uppercase tracking-wide", st?.current ? "text-espresso" : "text-cocoa/60")}>{step.label}</span>
                </li>
              );
            })}
          </ol>
        </>
      ) : (
        <p className="mt-2 text-sm text-cocoa">This order was cancelled. No delivery is scheduled.</p>
      )}
      <div className="mt-3 flex items-center justify-between gap-3">
        <span className="text-sm font-semibold text-espresso">{money(order.total)}</span>
        <Link href={`/orders/${order.id}/track`} className="btn-ghost !px-3.5 !py-2 text-xs">
          Open tracker <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Preview + confirm                                                   */
/* ------------------------------------------------------------------ */
export function PreviewCard({ preview, onPlaced }: { preview: Preview; onPlaced?: (order: Order) => void }) {
  const { token, refreshCart, setCartCount } = useSession();
  const [placed, setPlaced] = useState<Order | null>(null);
  const [firstOk, setFirstOk] = useState(false);
  const [secondOk, setSecondOk] = useState(false);
  const [needExtra, setNeedExtra] = useState<boolean>(!!preview.requires_extra_confirmation);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const secondsLeft = useSecondsLeft(preview.expires_at);
  const expired = secondsLeft !== null && secondsLeft <= 0;
  const highValue = preview.requires_extra_confirmation || needExtra || preview.total > preview.high_value_threshold;

  async function confirm() {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      // acknowledge_high_value is only true when the user ticked the second confirmation box.
      const order = await placeOrder(token, preview.confirmation_id, secondOk);
      setPlaced(order);
      await refreshCart();
      setCartCount(0);
      onPlaced?.(order);
    } catch (err) {
      const code = errorCode(err);
      if (code === "HIGH_VALUE_CONFIRMATION_REQUIRED") {
        setNeedExtra(true);
        setSecondOk(false);
      }
      setError({ code, message: errorText(err) });
      if (code === "CONFIRMATION_USED") void refreshCart();
    } finally {
      setBusy(false);
    }
  }

  if (placed) return <OrderConfirmedCard order={placed} fresh />;

  const recoverable = ["CART_CHANGED", "CONFIRMATION_EXPIRED", "CONFIRMATION_SUPERSEDED", "INVALID_CONFIRMATION", "CONFIRMATION_USED"].includes(error?.code || "");
  const fatal = ["BUDGET_EXCEEDED", "ALLERGEN_CONFLICT", "DIETARY_RESTRICTION", "RESTAURANT_CLOSED", "INVALID_CONFIRMATION"].includes(error?.code || "");
  const canConfirm = firstOk && (!needExtra || secondOk) && !expired && !busy && !fatal;

  return (
    <div className="overflow-hidden rounded-2xl border border-amber-300/70 bg-gradient-to-br from-amber-50 via-parchment to-parchment">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-900/10 bg-amber-100/60 px-4 py-2.5">
        <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-amber-900">
          <ShieldCheck className="h-4 w-4" aria-hidden /> Order preview · confirm to place
        </span>
        <span className={cx("chip tabular-nums", expired ? "bg-red-100 text-red-700" : "bg-white/80 text-cocoa")}>
          <Clock className="h-3 w-3" aria-hidden />
          {expired ? "Code expired" : secondsLeft === null ? `Valid ${preview.expires_in_seconds}s` : `Expires in ${mmss(secondsLeft)}`}
        </span>
      </div>

      <div className="p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="font-display text-xl font-semibold text-espresso">{preview.restaurant.name}</h3>
            <p className="text-xs text-cocoa">
              {preview.restaurant.cuisine} · {preview.restaurant.city} · rating {preview.restaurant.rating.toFixed(1)}
            </p>
          </div>
          <div className="text-right">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Estimated arrival</p>
            <p className="font-display text-lg font-semibold text-espresso">{preview.eta_minutes} min</p>
          </div>
        </div>

        <ul className="mt-3 divide-y divide-amber-900/10 rounded-xl bg-white/60 px-3">
          {preview.items.map((item) => (
            <li key={item.dish_id} className="flex items-center justify-between gap-3 py-2 text-sm">
              <span className="flex min-w-0 items-center gap-2">
                <VegMark vegType={item.veg_type} />
                <span className="truncate font-medium text-espresso">{item.name}</span>
                <span className="shrink-0 text-xs text-cocoa">× {item.quantity}</span>
              </span>
              <span className="shrink-0 tabular-nums text-espresso">{money(item.line_total)}</span>
            </li>
          ))}
        </ul>

        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl bg-white/60 px-3 py-2">
            <PriceRow label="Subtotal" value={money(preview.subtotal)} />
            <PriceRow label="Delivery fee" value={money(preview.delivery_fee)} />
            <PriceRow label="Tax (5%)" value={money(preview.tax)} />
            <PriceRow label="Total" value={money(preview.total)} strong />
          </div>
          <div className="rounded-xl bg-white/60 px-3 py-2 text-xs leading-relaxed text-cocoa">
            <p className="font-semibold text-espresso">Good to know</p>
            <p className="mt-1">
              ETA = {preview.eta_breakdown?.prep_minutes ?? "—"} min prep + {preview.eta_breakdown?.travel_minutes ?? "—"} min travel
              {preview.eta_breakdown ? ` (${preview.eta_breakdown.distance_km} km)` : ""}.
            </p>
            <p className="mt-1">This code is single-use, bound to your account and to this exact cart. It stops working if the cart changes.</p>
            <p className="mt-1 font-mono text-[10px] text-cocoa/70">confirmation: {preview.confirmation_id}</p>
          </div>
        </div>

        {highValue ? (
          <Notice tone="warning" className="mt-3" title={`Orders above ${money(preview.high_value_threshold)} need two confirmations`}>
            This total is <strong>{money(preview.total)}</strong>. Please confirm this amount a second time.
          </Notice>
        ) : null}

        {expired ? (
          <Notice tone="error" className="mt-3" title="This confirmation has expired">
            Ask Genie to preview the order again, or open <Link href="/orders/preview" className="underline">Review &amp; confirm</Link> to get a fresh code.
          </Notice>
        ) : null}

        <div className="mt-3 space-y-2">
          <label className="flex cursor-pointer items-start gap-2.5 rounded-xl bg-white/70 px-3 py-2.5 text-sm text-espresso">
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-amber-600" checked={firstOk} onChange={(e) => setFirstOk(e.target.checked)} disabled={expired} />
            <span>
              I confirm the items, delivery address and total of <strong>{money(preview.total)}</strong>.
            </span>
          </label>
          {needExtra ? (
            <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50/80 px-3 py-2.5 text-sm text-amber-950">
              <input type="checkbox" className="mt-0.5 h-4 w-4 accent-amber-600" checked={secondOk} onChange={(e) => setSecondOk(e.target.checked)} disabled={expired} />
              <span>
                I understand this order is above {money(preview.high_value_threshold)} and I confirm the total of <strong>{money(preview.total)}</strong> once more.
              </span>
            </label>
          ) : null}
        </div>

        {error ? (
          <Notice tone="error" className="mt-3" title="The order was not placed">
            {error.message}
            {recoverable ? (
              <span className="mt-1 block">
                <Link href="/cart" className="underline">Open cart</Link> or ask Genie for a fresh preview.
              </span>
            ) : null}
          </Notice>
        ) : null}

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button type="button" className="btn-accent" onClick={confirm} disabled={!canConfirm}>
            {busy ? <Spinner /> : <ShieldCheck className="h-4 w-4" aria-hidden />}
            {needExtra ? `Confirm again & place · ${money(preview.total)}` : `Place order · ${money(preview.total)}`}
          </button>
          <Link href="/cart" className="btn-ghost !px-4 !py-2 text-xs">
            <ShoppingBag className="h-3.5 w-3.5" aria-hidden /> Edit cart
          </Link>
          {!firstOk && !expired ? <span className="text-xs text-cocoa/70">Tick the box to enable confirmation.</span> : null}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Dispatcher                                                          */
/* ------------------------------------------------------------------ */
export function ChatCards({ card, onOrderPlaced }: { card: Card; onOrderPlaced?: (order: Order) => void }) {
  switch (card.type) {
    case "restaurants":
      return <RestaurantsCard data={card.data} />;
    case "menu":
      return <MenuCard data={card.data} />;
    case "cart":
      return <CartMiniCard cart={card.data as Cart} />;
    case "preview":
      return <PreviewCard preview={card.data as Preview} onPlaced={onOrderPlaced} />;
    case "order_confirmed":
      return <OrderConfirmedCard order={card.data as Order} />;
    case "tracking":
      return <TrackingCard order={card.data as Order} />;
    case "order_status": {
      const order = card.data as Order;
      return (
        <div className="rounded-2xl border border-amber-900/10 bg-cream/50 p-4">
          <div className="flex items-center gap-2">
            <Ban className="h-4 w-4 text-red-600" aria-hidden />
            <span className="font-semibold text-espresso">Order {order.id}</span>
            <StatusPill label={order.status_label} tone={statusTone(order.status)} />
          </div>
          <p className="mt-1 text-sm text-cocoa">
            {order.status === "cancelled" ? "This order was cancelled. You will not be charged for it." : `Current status: ${order.status_label}.`}
          </p>
          <Link href={`/orders/${order.id}/track`} className="btn-ghost mt-3 !px-3.5 !py-2 text-xs">
            Open tracker <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </div>
      );
    }
    default:
      return null;
  }
}

export { allergenLabel, Tag };
