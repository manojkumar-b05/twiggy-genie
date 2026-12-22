"use client";

import { CircleAlert, Flame, Leaf, Minus, Plus, Timer } from "lucide-react";
import { Rating, Spinner, Tag, VegMark, cx } from "@/components/ui";
import { allergenLabel, money } from "@/lib/format";
import type { Dish } from "@/lib/types";

interface DishRowProps {
  dish: Dish;
  quantity: number;
  busy?: boolean;
  disabled?: boolean;
  showReasons?: boolean;
  onAdd?: (dish: Dish) => void;
  onSetQuantity?: (dish: Dish, quantity: number) => void;
}

export function DishRow({ dish, quantity, busy, disabled, showReasons = true, onAdd, onSetQuantity }: DishRowProps) {
  const compatible = dish.compatible;
  const canOrder = compatible && !disabled;

  return (
    <div className={cx("flex flex-col gap-3 rounded-2xl border p-4 transition sm:flex-row sm:items-center", compatible ? "border-amber-900/10 bg-parchment/80" : "border-stone-200 bg-stone-50/70")}>
      <div className="min-w-0 flex-1">
        <div className="flex items-start gap-2.5">
          <VegMark vegType={dish.veg_type} className="mt-1" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <h4 className={cx("font-semibold leading-snug", compatible ? "text-espresso" : "text-cocoa/70")}>{dish.name}</h4>
              {dish.jain_friendly ? (
                <Tag tone="green">
                  <Leaf className="h-3 w-3" aria-hidden /> Jain-friendly
                </Tag>
              ) : null}
              {dish.spice_level >= 3 ? (
                <Tag tone="amber">
                  <Flame className="h-3 w-3" aria-hidden /> {dish.spice_label || "Spicy"}
                </Tag>
              ) : null}
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-cocoa">
              <Rating value={dish.rating} />
              <span className="inline-flex items-center gap-1">
                <Timer className="h-3 w-3" aria-hidden /> {dish.prep_minutes} min prep · ~{dish.estimated_eta_minutes} min delivery
              </span>
              {dish.allergens.length > 0 ? <span>Contains: {dish.allergens.map(allergenLabel).join(", ")}</span> : <span>No listed allergens</span>}
            </div>
            {!compatible && showReasons ? (
              <p className="mt-2 inline-flex flex-wrap items-center gap-1.5 rounded-lg bg-red-50 px-2 py-1 text-xs font-medium text-red-800">
                <CircleAlert className="h-3.5 w-3.5" aria-hidden />
                Not for your profile: {dish.incompatibility_reasons.join("; ")}
              </p>
            ) : null}
          </div>
        </div>
      </div>

      <div className="flex shrink-0 items-center justify-between gap-3 sm:justify-end">
        <span className={cx("font-display text-lg font-semibold", compatible ? "text-espresso" : "text-cocoa/60")}>{money(dish.price)}</span>
        {canOrder ? (
          quantity > 0 ? (
            <div className="inline-flex items-center rounded-full border border-amber-900/15 bg-parchment">
              <button
                type="button"
                className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-full text-espresso transition hover:bg-cream-deep disabled:opacity-40"
                onClick={() => onSetQuantity?.(dish, quantity - 1)}
                disabled={busy}
                aria-label={`Remove one ${dish.name}`}
              >
                <Minus className="h-4 w-4" aria-hidden />
              </button>
              <span className="w-7 text-center text-sm font-bold tabular-nums" aria-live="polite">
                {busy ? <Spinner className="mx-auto h-3.5 w-3.5" /> : quantity}
              </span>
              <button
                type="button"
                className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-full text-espresso transition hover:bg-cream-deep disabled:opacity-40"
                onClick={() => onSetQuantity?.(dish, quantity + 1)}
                disabled={busy || quantity >= 20}
                aria-label={`Add one more ${dish.name}`}
              >
                <Plus className="h-4 w-4" aria-hidden />
              </button>
            </div>
          ) : (
            <button type="button" className="btn-accent !px-4 !py-2 text-xs" onClick={() => onAdd?.(dish)} disabled={busy} aria-label={`Add ${dish.name} to cart`}>
              {busy ? <Spinner /> : <Plus className="h-3.5 w-3.5" aria-hidden />} Add
            </button>
          )
        ) : (
          <span className="chip bg-stone-200/80 text-stone-600">{compatible ? "Unavailable" : "Not compatible"}</span>
        )}
      </div>
    </div>
  );
}
