"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Clock, MapPin, ReceiptText, RefreshCw } from "lucide-react";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { EmptyState, Notice, PageHeader, Spinner, StatusPill, cx } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { dateTime, money, statusTone } from "@/lib/format";
import { ORDER_STEPS } from "@/lib/orders";
import type { Order } from "@/lib/types";

function OrdersInner() {
  const { token } = useSession();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api<{ ok: true; orders: Order[]; count: number }>("/api/orders", { token });
      setOrders(res.orders);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div>
      <PageHeader
        eyebrow="Order history"
        title="Your orders"
        subtitle="Every order placed from this session, with live status. Delivery progress follows a simulated, time-based lifecycle."
        actions={
          <button type="button" className="btn-ghost !px-4 !py-2 text-xs" onClick={() => void load()} disabled={loading}>
            {loading ? <Spinner /> : <RefreshCw className="h-3.5 w-3.5" aria-hidden />} Refresh
          </button>
        }
      />

      {error ? (
        <Notice tone="error" title="Could not load your orders" className="mb-4">
          {error}
        </Notice>
      ) : null}

      {loading && !orders ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-32 animate-pulse rounded-3xl bg-parchment/60" />
          ))}
        </div>
      ) : null}

      {orders && orders.length === 0 ? (
        <EmptyState
          icon={<ReceiptText className="h-6 w-6" />}
          title="No orders yet"
          action={
            <Link href="/restaurants" className="btn-accent !px-5 !py-3 text-sm">
              Find something delicious <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
          }
        >
          When you place an order, it will appear here with tracking, totals and the option to cancel while it is still being prepared.
        </EmptyState>
      ) : null}

      {orders && orders.length > 0 ? (
        <div className={cx("space-y-3", loading && "opacity-60")}>
          {orders.map((o) => (
            <article key={o.id} className="card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-cocoa/70">{o.id}</span>
                    <StatusPill label={o.status_label} tone={statusTone(o.status)} />
                    {o.high_value ? <span className="chip bg-amber-100 text-amber-900">Above ₹2,000</span> : null}
                  </div>
                  <h3 className="mt-1.5 font-display text-xl font-semibold text-espresso">{o.restaurant?.name || "Restaurant"}</h3>
                  <p className="mt-0.5 line-clamp-1 text-sm text-cocoa">
                    {o.items.map((it) => `${it.quantity} × ${it.name}`).join(", ")}
                  </p>
                </div>
                <div className="text-right">
                  <p className="font-display text-xl font-semibold text-espresso">{money(o.total)}</p>
                  <p className="text-[11px] text-cocoa/70">{dateTime(o.placed_at)}</p>
                </div>
              </div>

              {o.status !== "cancelled" ? (
                <div className="mt-3">
                  <div className="h-2 overflow-hidden rounded-full bg-amber-900/10">
                    <div className="h-full rounded-full bg-gradient-to-r from-amber-400 to-saffron" style={{ width: `${o.progress_percent}%` }} />
                  </div>
                  <div className="mt-1.5 hidden justify-between sm:flex">
                    {ORDER_STEPS.map((step) => {
                      const st = o.tracking.stages.find((s) => s.status === step.status);
                      return (
                        <span key={step.status} className={cx("text-[10px] font-semibold uppercase tracking-wide", st?.current ? "text-espresso" : st?.reached ? "text-cocoa" : "text-cocoa/40")}>
                          {step.label}
                        </span>
                      );
                    })}
                  </div>
                </div>
              ) : (
                <p className="mt-3 text-xs font-medium text-red-700">Cancelled {dateTime(o.cancelled_at)} — no delivery scheduled.</p>
              )}

              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-amber-900/10 pt-3 text-xs text-cocoa">
                <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5 text-saffron" aria-hidden />
                    {o.status === "delivered"
                      ? `Delivered ${dateTime(o.delivered_at)}`
                      : o.status === "cancelled"
                        ? `Placed ${dateTime(o.placed_at)}`
                        : o.remaining_minutes !== null
                          ? `~${o.remaining_minutes} min remaining (ETA ${o.eta_minutes} min)`
                          : `ETA ${o.eta_minutes} min`}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5 text-saffron" aria-hidden /> {o.delivery_address}
                  </span>
                </span>
                <Link href={`/orders/${o.id}/track`} className="btn-primary !px-4 !py-2 text-xs">
                  Track order <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                </Link>
              </div>
            </article>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export default function OrdersPage() {
  return (
    <SessionGate>
      <OrdersInner />
    </SessionGate>
  );
}
