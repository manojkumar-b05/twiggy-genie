"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, ShoppingBag, UtensilsCrossed } from "lucide-react";
import { DishRow } from "@/components/DishRow";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { EmptyState, Notice, Spinner, StatusPill, Toggle, cx } from "@/components/ui";
import { api, errorCode, errorText } from "@/lib/api";
import { money } from "@/lib/format";
import type { Dish, Restaurant } from "@/lib/types";
import { useDishCart } from "@/lib/useDishCart";

interface MenuResponse {
  ok: true;
  restaurant: Restaurant;
  dishes: Dish[];
  returned: number;
  total_dishes: number;
  compatible_count: number;
  note: string;
}

function MenuPageInner() {
  const params = useParams<{ id: string }>();
  const id = (params?.id || "").toString();
  const { token } = useSession();
  const [restaurant, setRestaurant] = useState<Restaurant | null>(null);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [totalDishes, setTotalDishes] = useState(0);
  const [compatibleCount, setCompatibleCount] = useState(0);
  const [onlyCompatible, setOnlyCompatible] = useState(true);
  const [maxEta, setMaxEta] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const { qtys, cart, busyId, error: cartError, setQuantity } = useDishCart(id);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    const query = new URLSearchParams();
    query.set("only_compatible", onlyCompatible ? "true" : "false");
    if (maxEta) query.set("max_eta", maxEta);
    try {
      const res = await api<MenuResponse>(`/api/restaurants/${id}/menu?${query.toString()}`, { token });
      setRestaurant(res.restaurant);
      setDishes(res.dishes);
      setTotalDishes(res.total_dishes);
      setCompatibleCount(res.compatible_count);
    } catch (err) {
      setError({ code: errorCode(err), message: errorText(err) });
    } finally {
      setLoading(false);
    }
  }, [id, onlyCompatible, maxEta, token]);

  useEffect(() => {
    void load();
  }, [load]);

  const vegCount = useMemo(() => dishes.filter((d) => d.compatible && d.veg_type === "veg").length, [dishes]);
  const nonVegCount = useMemo(() => dishes.filter((d) => d.compatible && d.veg_type !== "veg").length, [dishes]);

  if (!restaurant && loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading menu…
      </div>
    );
  }
  if (!restaurant) {
    return (
      <div className="mx-auto max-w-xl">
        <Notice tone="error" title="Menu not available">
          {error?.message || "This restaurant does not exist."}
        </Notice>
        <Link href="/restaurants" className="btn-ghost mt-4 !px-4 !py-2 text-xs">
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to restaurants
        </Link>
      </div>
    );
  }

  const r = restaurant;
  const cartMatches = cart && !cart.empty && cart.restaurant?.id === r.id ? cart : null;
  const cartFromOther = cart && !cart.empty && cart.restaurant?.id !== r.id ? cart : null;

  return (
    <div className="space-y-5">
      <Link href={`/restaurants/${r.id}`} className="inline-flex items-center gap-1.5 text-xs font-semibold text-cocoa transition hover:text-espresso">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> {r.name}
      </Link>

      <div className="card p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="eyebrow mb-1">Full menu</p>
            <h1 className="font-display text-3xl font-semibold tracking-tight text-espresso">{r.name}</h1>
            <p className="mt-1 text-sm text-cocoa">
              {r.cuisine} · {r.city} · open {r.open_hours}
              {r.estimated_delivery_minutes !== null ? ` · ~${r.estimated_delivery_minutes} min delivery` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {r.orderable ? <StatusPill label="Open now" tone="green" /> : <StatusPill label="Closed — not orderable" tone="red" />}
            <span className="chip bg-emerald-50 text-emerald-800">{compatibleCount} suit you</span>
            {onlyCompatible && !maxEta ? (
              <>
                {vegCount > 0 ? <span className="chip bg-cream-deep text-cocoa">{vegCount} veg</span> : null}
                {nonVegCount > 0 ? <span className="chip bg-cream-deep text-cocoa">{nonVegCount} egg / non-veg</span> : null}
              </>
            ) : null}
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-amber-900/10 pt-4">
          <Toggle checked={onlyCompatible} onChange={setOnlyCompatible} label="Only dishes I can eat" />
          <label className="inline-flex items-center gap-2 text-sm text-cocoa">
            Max delivery time
            <select className="input !w-auto !py-2 text-xs" value={maxEta} onChange={(e) => setMaxEta(e.target.value)} aria-label="Maximum delivery time">
              <option value="">Any</option>
              <option value="30">30 min</option>
              <option value="45">45 min</option>
              <option value="60">60 min</option>
            </select>
          </label>
          {maxEta ? <span className="text-xs text-cocoa/70">Showing dishes with ETA up to {maxEta} minutes.</span> : null}
        </div>
      </div>

      {!r.orderable ? (
        <Notice tone="warning" title="This restaurant is closed right now">
          Dishes are shown for reference only. Nothing can be added or ordered until it reopens ({r.open_hours}).
        </Notice>
      ) : null}

      {cartError ? (
        <Notice tone="error" title="That change was not saved">
          {cartError.message}
          {cartError.code === "CART_RESTAURANT_CONFLICT" ? (
            <span className="mt-1 block">
              <Link href="/cart" className="font-semibold underline">
                Open your cart
              </Link>{" "}
              to clear items from {cart?.restaurant?.name}.
            </span>
          ) : null}
          {cartError.code === "BUDGET_EXCEEDED" ? (
            <span className="mt-1 block">
              <Link href="/profile" className="font-semibold underline">
                Review your budget
              </Link>{" "}
              or pick a cheaper dish.
            </span>
          ) : null}
        </Notice>
      ) : null}
      {cartFromOther ? (
        <Notice tone="info">
          Your cart has items from {cartFromOther.restaurant?.name}. One order = one restaurant.{" "}
          <Link href="/cart" className="font-semibold underline">
            Open cart
          </Link>{" "}
          to clear it first.
        </Notice>
      ) : null}

      {loading ? (
        <div className="space-y-2.5">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-2xl bg-parchment/60" />
          ))}
        </div>
      ) : dishes.length === 0 ? (
        <EmptyState
          icon={<UtensilsCrossed className="h-6 w-6" />}
          title={onlyCompatible || maxEta ? "No dishes match these filters" : "No dishes on this menu"}
          action={
            onlyCompatible || maxEta ? (
              <button
                type="button"
                className="btn-primary !px-4 !py-2.5 text-xs"
                onClick={() => {
                  setOnlyCompatible(false);
                  setMaxEta("");
                }}
              >
                Show the full menu
              </button>
            ) : undefined
          }
        >
          {onlyCompatible && maxEta
            ? `None of the ${compatibleCount} dishes that suit your profile can arrive within ${maxEta} minutes. Try a longer time or show the full menu.`
            : `None of the ${totalDishes} dishes here fit your diet and allergen profile. Ask Genie for a safe alternative near you.`}
        </EmptyState>
      ) : (
        <div className={cx("space-y-2.5", !onlyCompatible && "pb-4")}>
          {dishes.map((dish) => (
            <DishRow
              key={dish.id}
              dish={dish}
              quantity={qtys[dish.id] || 0}
              busy={busyId === dish.id}
              disabled={!r.orderable || Boolean(cartFromOther)}
              showReasons={!onlyCompatible}
              onAdd={(d) => void setQuantity(d, 1)}
              onSetQuantity={(d, q) => void setQuantity(d, q)}
            />
          ))}
          {!onlyCompatible ? (
            <p className="pt-1 text-xs text-cocoa/70">
              Dishes marked &ldquo;Not for your profile&rdquo; are blocked by the server if you try to add them. They are shown only so you can see why.
            </p>
          ) : null}
        </div>
      )}

      {cartMatches ? (
        <div className="sticky bottom-20 z-30 md:bottom-6">
          <div className="card mx-auto flex max-w-2xl flex-wrap items-center justify-between gap-3 px-4 py-3 shadow-[0_24px_50px_-24px_rgba(80,45,10,0.55)]">
            <div className="flex items-center gap-3 text-sm">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-espresso text-amber-300">
                <ShoppingBag className="h-4 w-4" aria-hidden />
              </span>
              <div>
                <p className="font-semibold text-espresso">
                  {cartMatches.item_count} item{cartMatches.item_count === 1 ? "" : "s"} · {money(cartMatches.total)}
                </p>
                <p className="text-[11px] text-cocoa">
                  {cartMatches.eta_minutes !== null ? `~${cartMatches.eta_minutes} min delivery · ` : ""}+ {money(cartMatches.delivery_fee)} delivery &amp; {money(cartMatches.tax)} tax included
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Link href="/cart" className="btn-ghost !px-4 !py-2 text-xs">
                View cart
              </Link>
              <Link href="/orders/preview" className="btn-accent !px-4 !py-2 text-xs">
                Review &amp; confirm <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default function MenuPage() {
  return (
    <SessionGate>
      <MenuPageInner />
    </SessionGate>
  );
}
