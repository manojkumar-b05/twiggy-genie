"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, CircleCheck, Clock, MapPin, ReceiptText, Sparkles } from "lucide-react";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { Notice, PriceRow, Spinner, StatusPill, VegMark } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { dateTime, money, statusTone } from "@/lib/format";
import type { Order } from "@/lib/types";

function ConfirmationInner() {
  const params = useParams<{ id: string }>();
  const oid = decodeURIComponent((params?.id || "").toString());
  const { token } = useSession();
  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    (async () => {
      try {
        const res = await api<{ ok: true; order: Order }>(`/api/orders/${oid}`, { token });
        if (!cancelled) setOrder(res.order);
      } catch (err) {
        if (!cancelled) setError(errorText(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [oid, token]);

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading your order…
      </div>
    );
  }
  if (error || !order) {
    return (
      <div className="mx-auto max-w-xl">
        <Notice tone="error" title="Order not found">
          {error || "This order does not exist for your session."}
        </Notice>
        <Link href="/orders" className="btn-ghost mt-4 !px-4 !py-2 text-xs">
          <ArrowLeftIcon /> Back to orders
        </Link>
      </div>
    );
  }

  const o = order;
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <section className="relative overflow-hidden rounded-[2rem] bg-espresso px-6 py-9 text-center text-cream sm:px-10">
        <div className="absolute -left-12 -top-16 h-48 w-48 rounded-full bg-saffron/30 blur-3xl" aria-hidden />
        <div className="absolute -bottom-20 -right-10 h-52 w-52 rounded-full bg-leaf/35 blur-3xl" aria-hidden />
        <div className="relative">
          <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-emerald-500 text-white shadow-[0_18px_36px_-14px_rgba(16,185,129,0.9)]">
            <CircleCheck className="h-8 w-8" aria-hidden />
          </span>
          <p className="mt-4 text-[11px] font-semibold uppercase tracking-[0.22em] text-amber-300">Order confirmed</p>
          <h1 className="mt-1.5 font-display text-3xl font-semibold tracking-tight sm:text-4xl">The kitchen is on it.</h1>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-cream/80">
            {o.restaurant?.name} has your order <span className="font-mono font-semibold text-cream">{o.id}</span>. Estimated arrival in about {o.eta_minutes} minutes.
          </p>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
            <Link href={`/orders/${o.id}/track`} className="btn-accent !px-5 !py-3 text-sm">
              <Sparkles className="h-4 w-4" aria-hidden /> Track live status <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
            <Link href="/restaurants" className="inline-flex items-center gap-2 rounded-full border border-cream/25 px-5 py-3 text-sm font-semibold text-cream transition hover:bg-cream/10">
              Order something else
            </Link>
          </div>
        </div>
      </section>

      <section className="card p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="eyebrow mb-1">Receipt</p>
            <h2 className="font-display text-2xl font-semibold text-espresso">{o.restaurant?.name}</h2>
            <p className="text-xs text-cocoa">
              {o.restaurant?.cuisine} · {o.restaurant?.city} · placed {dateTime(o.placed_at)}
            </p>
          </div>
          <StatusPill label={o.status_label} tone={statusTone(o.status)} />
        </div>

        <ul className="mt-4 divide-y divide-amber-900/10 border-t border-amber-900/10">
          {o.items.map((item) => (
            <li key={item.dish_id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
              <span className="flex min-w-0 items-center gap-2">
                <VegMark vegType={item.veg_type} />
                <span className="truncate font-medium text-espresso">{item.name}</span>
                <span className="shrink-0 text-xs text-cocoa">× {item.quantity}</span>
              </span>
              <span className="shrink-0 tabular-nums text-espresso">{money(item.line_total)}</span>
            </li>
          ))}
        </ul>

        <div className="mt-3 max-w-sm sm:ml-auto">
          <PriceRow label="Subtotal" value={money(o.subtotal)} />
          <PriceRow label="Delivery fee" value={money(o.delivery_fee)} />
          <PriceRow label="Tax (5%)" value={money(o.tax)} />
          <PriceRow label="Total" value={money(o.total)} strong />
        </div>

        <div className="mt-4 grid gap-3 border-t border-amber-900/10 pt-4 text-sm sm:grid-cols-2">
          <div className="flex items-start gap-2.5">
            <Clock className="mt-0.5 h-4 w-4 shrink-0 text-saffron" aria-hidden />
            <div>
              <p className="font-semibold text-espresso">Estimated delivery</p>
              <p className="text-xs text-cocoa">
                {o.eta_minutes} min from placing · around {dateTime(o.estimated_delivery_at)}
              </p>
            </div>
          </div>
          <div className="flex items-start gap-2.5">
            <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-saffron" aria-hidden />
            <div>
              <p className="font-semibold text-espresso">Delivering to</p>
              <p className="text-xs text-cocoa">{o.delivery_address}</p>
            </div>
          </div>
        </div>
        <p className="mt-4 text-[11px] leading-relaxed text-cocoa/65">{o.tracking.note}</p>
      </section>

      <div className="flex justify-center">
        <Link href="/orders" className="btn-ghost !px-4 !py-2 text-xs">
          <ReceiptText className="h-3.5 w-3.5" aria-hidden /> View all orders
        </Link>
      </div>
    </div>
  );
}

function ArrowLeftIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="h-3.5 w-3.5" aria-hidden>
      <path d="M19 12H5M12 19l-7-7 7-7" />
    </svg>
  );
}

export default function ConfirmationPage() {
  return (
    <SessionGate>
      <ConfirmationInner />
    </SessionGate>
  );
}
