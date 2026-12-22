"use client";

import Link from "next/link";
import { Clock, MapPin } from "lucide-react";
import { Rating, Tag, cx } from "@/components/ui";
import { money } from "@/lib/format";
import type { Restaurant } from "@/lib/types";

export function RestaurantCard({ restaurant, compact }: { restaurant: Restaurant; compact?: boolean }) {
  const r = restaurant;
  return (
    <Link
      href={`/restaurants/${r.id}`}
      className={cx(
        "card group flex flex-col gap-3 p-5 transition duration-200 hover:-translate-y-0.5 hover:border-amber-900/25 hover:shadow-[0_20px_40px_-24px_rgba(80,45,10,0.45)]",
        compact && "p-4",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className={cx("truncate font-display font-semibold tracking-tight text-espresso group-hover:text-saffron", compact ? "text-lg" : "text-xl")}>
            {r.name}
          </h3>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-cocoa">
            <span>{r.cuisine}</span>
            <span className="text-cocoa/40">·</span>
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3 w-3" aria-hidden /> {r.city}
            </span>
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <Rating value={r.rating} />
          <span className="text-[11px] font-semibold text-leaf">{r.price_level}</span>
        </div>
      </div>

      {!compact && r.description ? <p className="line-clamp-2 text-sm leading-relaxed text-cocoa">{r.description}</p> : null}

      {!compact && r.top_compatible_dishes.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {r.top_compatible_dishes.slice(0, 3).map((d) => (
            <Tag key={d.id}>{d.name}</Tag>
          ))}
        </div>
      ) : null}

      <div className="mt-auto flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-amber-900/10 pt-3 text-xs text-cocoa">
        <span className="inline-flex items-center gap-1.5 font-semibold text-espresso">
          <Clock className="h-3.5 w-3.5 text-saffron" aria-hidden />
          {r.estimated_delivery_minutes !== null ? `${r.estimated_delivery_minutes} min` : "—"}
        </span>
        <span>
          {r.compatible_dish_count} of {r.total_dish_count} dishes suit you
        </span>
        {r.price_range ? (
          <span className="ml-auto font-medium text-cocoa/80">
            {money(r.price_range.min)}–{money(r.price_range.max)}
          </span>
        ) : null}
      </div>
    </Link>
  );
}
