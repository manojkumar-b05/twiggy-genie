"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Ban, Check, Clock, FastForward, Info, MapPin, RefreshCw } from "lucide-react";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { Notice, PriceRow, Spinner, StatusPill, VegMark, cx } from "@/components/ui";
import { api, errorCode, errorText } from "@/lib/api";
import { clockTime, dateTime, money, statusTone } from "@/lib/format";
import { isTerminalOrder } from "@/lib/orders";
import type { Order } from "@/lib/types";

function TrackInner() {
  const params = useParams<{ id: string }>();
  const oid = decodeURIComponent((params?.id || "").toString());
  const { token } = useSession();
  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<{ code: string; message: string } | null>(null);
  const [busy, setBusy] = useState<"refresh" | "cancel" | "advance" | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const statusRef = useRef<string>("");

  const load = useCallback(
    async (silent = false) => {
      if (!token) return;
      if (!silent) setLoading(true);
      try {
        const res = await api<{ ok: true; order: Order }>(`/api/orders/${oid}`, { token });
        setOrder(res.order);
        statusRef.current = res.order.status;
        setError(null);
      } catch (err) {
        if (!silent) setError(errorText(err));
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [oid, token],
  );

  useEffect(() => {
    void load();
  }, [load]);

  // Poll while the order is still moving.
  useEffect(() => {
    const id = window.setInterval(() => {
      if (!document.hidden && statusRef.current && !isTerminalOrder(statusRef.current)) void load(true);
    }, 8000);
    return () => window.clearInterval(id);
  }, [load]);

  async function refresh() {
    setBusy("refresh");
    setActionError(null);
    await load(true);
    setBusy(null);
  }

  async function cancelOrder() {
    if (!token) return;
    setBusy("cancel");
    setActionError(null);
    try {
      const res = await api<{ ok: true; order: Order }>(`/api/orders/${oid}/cancel`, { method: "POST", token });
      setOrder(res.order);
      statusRef.current = res.order.status;
      setConfirmCancel(false);
    } catch (err) {
      setActionError({ code: errorCode(err), message: errorText(err) });
      setConfirmCancel(false);
    } finally {
      setBusy(null);
    }
  }

  async function advance() {
    if (!token) return;
    setBusy("advance");
    setActionError(null);
    try {
      const res = await api<{ ok: true; order: Order }>(`/api/orders/${oid}/advance`, { method: "POST", token });
      setOrder(res.order);
      statusRef.current = res.order.status;
    } catch (err) {
      setActionError({ code: errorCode(err), message: errorText(err) });
      // A delivery in progress may have just finished; refresh to show the truth.
      await load(true);
    } finally {
      setBusy(null);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading order…
      </div>
    );
  }
  if (error || !order) {
    return (
      <div className="mx-auto max-w-xl">
        <Notice tone="error" title="Could not open this order">
          {error || "This order does not exist for your session."}
        </Notice>
        <Link href="/orders" className="btn-ghost mt-4 !px-4 !py-2 text-xs">
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to orders
        </Link>
      </div>
    );
  }

  const o = order;
  const cancelled = o.status === "cancelled";
  const delivered = o.status === "delivered";
  const nextLabel = o.next_status ? o.next_status.replace(/_/g, " ") : null;

  return (
    <div className="space-y-5">
      <Link href="/orders" className="inline-flex items-center gap-1.5 text-xs font-semibold text-cocoa transition hover:text-espresso">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> All orders
      </Link>

      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow mb-1">Track order</p>
          <h1 className="font-display text-3xl font-semibold tracking-tight text-espresso sm:text-4xl">
            <span className="font-mono text-2xl sm:text-3xl">{o.id}</span>
          </h1>
          <p className="mt-1.5 text-sm text-cocoa">
            {o.restaurant?.name} · {o.item_count} item{o.item_count === 1 ? "" : "s"} · {money(o.total)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill label={o.status_label} tone={statusTone(o.status)} />
          <button type="button" className="btn-ghost !px-3.5 !py-2 text-xs" onClick={() => void refresh()} disabled={busy !== null}>
            {busy === "refresh" ? <Spinner /> : <RefreshCw className="h-3.5 w-3.5" aria-hidden />} Refresh
          </button>
        </div>
      </div>

      {actionError ? (
        <Notice tone="error" title="Action not completed">
          {actionError.message}
        </Notice>
      ) : null}

      {cancelled ? (
        <Notice tone="info" title="This order was cancelled">
          Cancelled {dateTime(o.cancelled_at)}. No delivery is scheduled and nothing further will be charged.
        </Notice>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[1.45fr_1fr]">
        {/* Tracking */}
        <section className="card p-5 sm:p-6">
          {!cancelled ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Current status</p>
                  <p className="font-display text-2xl font-semibold text-espresso">{o.status_label}</p>
                </div>
                <div className="text-right">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">{delivered ? "Delivered" : "Arriving in about"}</p>
                  <p className="font-display text-2xl font-semibold text-saffron">{delivered ? clockTime(o.delivered_at) : `${o.remaining_minutes ?? 0} min`}</p>
                </div>
              </div>
              <div className="mt-4 h-2.5 overflow-hidden rounded-full bg-amber-900/10">
                <div className="h-full rounded-full bg-gradient-to-r from-amber-400 to-saffron transition-all duration-700" style={{ width: `${o.progress_percent}%` }} />
              </div>
              <p className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-cocoa">
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5 text-saffron" aria-hidden /> Placed {clockTime(o.placed_at)} · ETA {o.eta_minutes} min · expected {clockTime(o.estimated_delivery_at)}
                </span>
                <span>{o.progress_percent}%</span>
              </p>
            </>
          ) : null}

          <ol className="mt-6 space-y-0">
            {o.tracking.stages.map((stage, idx) => {
              const isLast = idx === o.tracking.stages.length - 1;
              return (
                <li key={stage.status} className="relative flex gap-3 pb-5 last:pb-0">
                  {!isLast ? (
                    <span
                      className={cx("absolute left-[13px] top-7 h-[calc(100%-1.25rem)] w-0.5", o.tracking.stages[idx + 1]?.reached ? "bg-saffron" : "bg-amber-900/10")}
                      aria-hidden
                    />
                  ) : null}
                  <span
                    className={cx(
                      "relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 text-xs",
                      stage.reached
                        ? "border-saffron bg-saffron text-white"
                        : stage.current
                          ? "border-saffron bg-parchment text-saffron"
                          : "border-amber-900/15 bg-parchment text-cocoa/40",
                    )}
                  >
                    {stage.reached ? <Check className="h-3.5 w-3.5" aria-hidden /> : <span className="h-1.5 w-1.5 rounded-full bg-current" />}
                  </span>
                  <div className="flex min-w-0 flex-1 items-baseline justify-between gap-3 pt-0.5">
                    <div>
                      <p className={cx("text-sm font-semibold", stage.reached || stage.current ? "text-espresso" : "text-cocoa/55")}>{stage.label}</p>
                      {stage.current ? <p className="text-[11px] font-semibold uppercase tracking-wider text-saffron">{cancelled ? "Was in progress" : "Now"}</p> : null}
                    </div>
                    <span className="shrink-0 text-xs tabular-nums text-cocoa/65">{stage.at ? clockTime(stage.at) : "—"}</span>
                  </div>
                </li>
              );
            })}
          </ol>

          {o.tracking.events.length > 0 ? (
            <div className="mt-5 border-t border-amber-900/10 pt-4">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Activity</p>
              <ul className="mt-2 space-y-2">
                {[...o.tracking.events].reverse().map((ev, i) => (
                  <li key={i} className="flex items-start justify-between gap-3 text-xs text-cocoa">
                    <span>
                      <span className="font-semibold text-espresso">{ev.label}</span> — {ev.note}
                    </span>
                    <span className="shrink-0 tabular-nums text-cocoa/60">{clockTime(ev.at)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <p className="mt-5 flex items-start gap-2 rounded-2xl bg-cream/70 p-3 text-[11px] leading-relaxed text-cocoa/80">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /> {o.tracking.note}
          </p>
        </section>

        {/* Summary + actions */}
        <aside className="space-y-4">
          <section className="card p-5">
            <h2 className="font-display text-xl font-semibold text-espresso">Order details</h2>
            <p className="mt-0.5 text-xs text-cocoa">
              {o.restaurant?.name} · {o.restaurant?.cuisine} · {o.restaurant?.city}
            </p>
            <ul className="mt-3 divide-y divide-amber-900/10 border-y border-amber-900/10">
              {o.items.map((item) => (
                <li key={item.dish_id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span className="flex min-w-0 items-center gap-2">
                    <VegMark vegType={item.veg_type} />
                    <span className="truncate text-espresso">{item.name}</span>
                    <span className="shrink-0 text-xs text-cocoa">× {item.quantity}</span>
                  </span>
                  <span className="shrink-0 tabular-nums text-espresso">{money(item.line_total)}</span>
                </li>
              ))}
            </ul>
            <div className="mt-3">
              <PriceRow label="Subtotal" value={money(o.subtotal)} />
              <PriceRow label="Delivery fee" value={money(o.delivery_fee)} />
              <PriceRow label="Tax (5%)" value={money(o.tax)} />
              <PriceRow label="Total" value={money(o.total)} strong />
            </div>
            <p className="mt-3 flex items-start gap-2 text-xs text-cocoa">
              <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-saffron" aria-hidden /> {o.delivery_address}
            </p>

            {o.can_cancel ? (
              <div className="mt-4 border-t border-amber-900/10 pt-4">
                {confirmCancel ? (
                  <div className="rounded-2xl border border-red-200 bg-red-50/80 p-3">
                    <p className="text-sm font-semibold text-red-900">Cancel this order?</p>
                    <p className="mt-0.5 text-xs text-red-800">Cancellation is final once confirmed. You will need to order again.</p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <button type="button" className="btn-small bg-red-700 text-white hover:bg-red-800" onClick={() => void cancelOrder()} disabled={busy !== null}>
                        {busy === "cancel" ? <Spinner className="h-3.5 w-3.5" /> : <Ban className="h-3.5 w-3.5" aria-hidden />} Yes, cancel order
                      </button>
                      <button type="button" className="btn-ghost !px-3.5 !py-2 text-xs" onClick={() => setConfirmCancel(false)} disabled={busy !== null}>
                        Keep my order
                      </button>
                    </div>
                  </div>
                ) : (
                  <button type="button" className="btn-ghost w-full !py-2.5 text-xs text-red-700 hover:border-red-200 hover:bg-red-50" onClick={() => setConfirmCancel(true)}>
                    <Ban className="h-3.5 w-3.5" aria-hidden /> Cancel order
                  </button>
                )}
                <p className="mt-2 text-[11px] text-cocoa/65">You can cancel while the order is placed, confirmed or being prepared.</p>
              </div>
            ) : (
              <p className="mt-4 border-t border-amber-900/10 pt-4 text-[11px] text-cocoa/65">
                {cancelled ? "This order is cancelled." : delivered ? "Delivered orders cannot be cancelled." : "This order is on its way and can no longer be cancelled."}
              </p>
            )}
          </section>

          {!cancelled && !delivered && o.next_status ? (
            <section className="card-soft p-4">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-cocoa/60">Demo control</p>
              <p className="mt-1 text-xs leading-relaxed text-cocoa">
                Real delivery partners are not connected. Use this button to move the simulated kitchen and rider to the next stage
                {nextLabel ? ` (“${nextLabel}”)` : ""}.
              </p>
              <button type="button" className="btn-primary mt-3 w-full !py-2.5 text-xs" onClick={() => void advance()} disabled={busy !== null}>
                {busy === "advance" ? <Spinner /> : <FastForward className="h-3.5 w-3.5" aria-hidden />} Advance status (demo)
              </button>
            </section>
          ) : null}

          <div className="flex flex-wrap gap-2">
            <Link href="/restaurants" className="btn-ghost !px-4 !py-2 text-xs">
              Order again later
            </Link>
            <Link href="/chat" className="btn-ghost !px-4 !py-2 text-xs">
              Ask Genie
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}

export default function TrackPage() {
  return (
    <SessionGate>
      <TrackInner />
    </SessionGate>
  );
}
