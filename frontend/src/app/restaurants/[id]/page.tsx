"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Clock, Info, MapPin, ShieldAlert, Star, Timer, UtensilsCrossed } from "lucide-react";
import { DishRow } from "@/components/DishRow";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { Notice, PageHeader, Spinner, StatusPill, Tag, cx } from "@/components/ui";
import { api, errorCode, errorText } from "@/lib/api";
import { money } from "@/lib/format";
import type { Dish, Restaurant } from "@/lib/types";
import { useDishCart } from "@/lib/useDishCart";

interface DetailResponse {
  ok: true;
  restaurant: Restaurant;
}

interface MenuResponse {
  ok: true;
  restaurant: Restaurant;
  dishes: Dish[];
  total_dishes: number;
  compatible_count: number;
  note: string;
}

function RestaurantDetail() {
  const params = useParams<{ id: string }>();
  const id = (params?.id || "").toString();
  const { token } = useSession();
  const [restaurant, setRestaurant] = useState<Restaurant | null>(null);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [compatibleCount, setCompatibleCount] = useState(0);
  const [totalDishes, setTotalDishes] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const { qtys, cart, busyId, error: cartError, setQuantity } = useDishCart(id);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [detail, menu] = await Promise.all([
        api<DetailResponse>(`/api/restaurants/${id}`, { token }),
        api<MenuResponse>(`/api/restaurants/${id}/menu`, { token }),
      ]);
      setRestaurant(detail.restaurant);
      setDishes(menu.dishes);
      setCompatibleCount(menu.compatible_count);
      setTotalDishes(menu.total_dishes);
    } catch (err) {
      setError({ code: errorCode(err), message: errorText(err) });
    } finally {
      setLoading(false);
    }
  }, [id, token]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading restaurant…
      </div>
    );
  }

  if (error || !restaurant) {
    return (
      <div className="mx-auto max-w-xl">
        <Notice tone="error" title="Restaurant not available">
          {error?.message || "This restaurant does not exist."}
        </Notice>
        <Link href="/restaurants" className="btn-ghost mt-4 !px-4 !py-2 text-xs">
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to restaurants
        </Link>
      </div>
    );
  }

  const r = restaurant;
  const previewDishes = [...dishes].sort((a, b) => Number(b.compatible) - Number(a.compatible) || b.rating - a.rating).slice(0, 8);
  const cartMatches = cart && !cart.empty && cart.restaurant?.id === r.id ? cart : null;
  const cartFromOther = cart && !cart.empty && cart.restaurant?.id !== r.id ? cart : null;
  const handleSet = (dish: Dish, quantity: number) => {
    if (cartFromOther) return;
    void setQuantity(dish, quantity);
  };

  return (
    <div className="space-y-6">
      <Link href="/restaurants" className="inline-flex items-center gap-1.5 text-xs font-semibold text-cocoa transition hover:text-espresso">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> All restaurants
      </Link>

      <section className="card overflow-hidden">
        <div className="relative bg-gradient-to-br from-espresso via-[#3a2817] to-[#52351c] px-6 py-8 text-cream sm:px-8">
          <div className="absolute -right-10 -top-16 h-52 w-52 rounded-full bg-saffron/25 blur-3xl" aria-hidden />
          <div className="relative flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
            <div className="min-w-0">
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <Tag tone="amber">{r.cuisine}</Tag>
                <span className="chip bg-cream/10 text-cream/85">
                  <MapPin className="h-3 w-3" aria-hidden /> {r.city}
                </span>
                {r.orderable ? <StatusPill label="Open now" tone="green" /> : <StatusPill label="Closed" tone="red" />}
              </div>
              <h1 className="font-display text-3xl font-semibold tracking-tight sm:text-4xl">{r.name}</h1>
              <p className="mt-2 max-w-2xl text-sm leading-relaxed text-cream/80">{r.description || "No description provided."}</p>
              {r.description_flagged ? (
                <p className="mt-2 inline-flex items-center gap-1.5 text-xs text-amber-200/90">
                  <ShieldAlert className="h-3.5 w-3.5" aria-hidden /> Some dataset text was removed because it looked like an injected instruction.
                </p>
              ) : null}
            </div>
            <div className="flex shrink-0 items-center gap-5">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wider text-cream/55">Rating</p>
                <p className="flex items-center gap-1.5 font-display text-2xl font-semibold">
                  <Star className="h-4.5 w-4.5 fill-amber-400 text-amber-400" aria-hidden /> {r.rating.toFixed(1)}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wider text-cream/55">Price</p>
                <p className="font-display text-2xl font-semibold text-amber-300">{r.price_level}</p>
                {r.price_range ? (
                  <p className="text-[11px] text-cream/60">
                    {money(r.price_range.min)}–{money(r.price_range.max)}
                  </p>
                ) : null}
              </div>
            </div>
          </div>
        </div>

        <div className="grid gap-3 p-5 sm:grid-cols-3 sm:p-6">
          <div className="card-soft flex items-start gap-3 p-3.5">
            <Clock className="mt-0.5 h-4.5 w-4.5 shrink-0 text-saffron" aria-hidden />
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Estimated delivery</p>
              <p className="font-display text-xl font-semibold text-espresso">{r.estimated_delivery_minutes !== null ? `${r.estimated_delivery_minutes} min` : "—"}</p>
              <p className="text-[11px] text-cocoa/70">Fastest suitable dish, incl. travel</p>
            </div>
          </div>
          <div className="card-soft flex items-start gap-3 p-3.5">
            <UtensilsCrossed className="mt-0.5 h-4.5 w-4.5 shrink-0 text-saffron" aria-hidden />
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">For your profile</p>
              <p className="font-display text-xl font-semibold text-espresso">
                {compatibleCount} <span className="text-sm font-medium text-cocoa">of {totalDishes} dishes</span>
              </p>
              <p className="text-[11px] text-cocoa/70">Checked for diet and allergens</p>
            </div>
          </div>
          <div className="card-soft flex items-start gap-3 p-3.5">
            <Timer className="mt-0.5 h-4.5 w-4.5 shrink-0 text-saffron" aria-hidden />
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Open hours</p>
              <p className="font-display text-xl font-semibold text-espresso">{r.open_hours}</p>
              <p className="text-[11px] text-cocoa/70">{r.distance_km.toFixed(1)} km from your location</p>
            </div>
          </div>
        </div>
      </section>

      {!r.orderable ? (
        <Notice tone="warning" title="This restaurant is closed right now">
          It is hidden from search and cannot accept orders. Come back during open hours ({r.open_hours}) or pick another open kitchen.
        </Notice>
      ) : null}

      <section>
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="eyebrow mb-1">Menu highlights</p>
            <h2 className="font-display text-2xl font-semibold tracking-tight text-espresso">Dishes that suit you first</h2>
          </div>
          <Link href={`/restaurants/${r.id}/menu`} className="btn-ghost !px-4 !py-2.5 text-xs">
            View full menu ({totalDishes}) <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </div>

        {cartError ? (
          <div className="mb-3">
            <Notice tone="error" title="That item was not added">
              {cartError.message}
              {cartError.code === "CART_RESTAURANT_CONFLICT" ? (
                <span className="mt-1 block">
                  Your cart has items from {cart?.restaurant?.name}.{" "}
                  <Link href="/cart" className="font-semibold underline">
                    Open cart
                  </Link>{" "}
                  to clear or finish that order first.
                </span>
              ) : null}
              {cartError.code === "BUDGET_EXCEEDED" ? (
                <span className="mt-1 block">
                  <Link href="/profile" className="font-semibold underline">
                    Review your budget in Profile
                  </Link>{" "}
                  or choose a cheaper dish.
                </span>
              ) : null}
            </Notice>
          </div>
        ) : null}

        {cartFromOther ? (
          <div className="mb-3">
            <Notice tone="info">
              Your cart already has items from {cartFromOther.restaurant?.name}. Each order comes from one restaurant —{" "}
              <Link href="/cart" className="font-semibold underline">
                open your cart
              </Link>{" "}
              if you want to start fresh.
            </Notice>
          </div>
        ) : null}

        <div className="space-y-2.5">
          {previewDishes.map((dish) => (
            <DishRow
              key={dish.id}
              dish={dish}
              quantity={qtys[dish.id] || 0}
              busy={busyId === dish.id}
              disabled={!r.orderable || Boolean(cartFromOther)}
              onAdd={(d) => handleSet(d, 1)}
              onSetQuantity={handleSet}
            />
          ))}
        </div>
      </section>

      {cartMatches ? (
        <div className="sticky bottom-20 z-30 md:bottom-6">
          <div className={cx("card mx-auto flex max-w-2xl flex-wrap items-center justify-between gap-3 px-4 py-3 shadow-[0_24px_50px_-24px_rgba(80,45,10,0.55)]")}>
            <div className="flex items-center gap-3 text-sm">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-espresso text-amber-300">
                <UtensilsCrossed className="h-4 w-4" aria-hidden />
              </span>
              <div>
                <p className="font-semibold text-espresso">
                  {cartMatches.item_count} item{cartMatches.item_count === 1 ? "" : "s"} · {money(cartMatches.total)}
                </p>
                <p className="text-[11px] text-cocoa">From {cartMatches.restaurant?.name}</p>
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

      <p className="flex items-start gap-2 text-xs leading-relaxed text-cocoa/70">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
        Prices include the dish only. A flat delivery fee and 5% tax are added at cart and preview. ETA combines preparation time with travel time from the
        restaurant to your location.
      </p>
    </div>
  );
}

export default function RestaurantDetailPage() {
  return (
    <SessionGate>
      <RestaurantDetail />
    </SessionGate>
  );
}
