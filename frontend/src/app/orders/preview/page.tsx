"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Info, ShieldCheck } from "lucide-react";
import { PreviewCard } from "@/components/ChatCards";
import { SessionGate } from "@/components/SessionGate";
import { Notice, PageHeader, Spinner } from "@/components/ui";
import { useSession } from "@/components/providers";
import { api, errorCode, errorText } from "@/lib/api";
import type { Preview } from "@/lib/types";

function PreviewPageInner() {
  const router = useRouter();
  const { token, profile } = useSession();
  const [preview, setPreview] = useState<Preview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api<Preview>("/api/orders/preview", { method: "POST", token, body: {} });
      setPreview(res);
      try {
        window.sessionStorage.setItem("twiggy_preview", JSON.stringify(res));
      } catch {
        /* storage optional */
      }
    } catch (err) {
      setPreview(null);
      setError({ code: errorCode(err), message: errorText(err) });
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="mx-auto max-w-3xl">
      <Link href="/cart" className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-cocoa transition hover:text-espresso">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> Back to cart
      </Link>
      <PageHeader
        eyebrow="Checkout"
        title="Review & confirm"
        subtitle="Check every detail below. Placing the order needs your explicit confirmation, and the order is created atomically — either it is placed once, or not at all."
      />

      {loading ? (
        <div className="card flex items-center justify-center gap-2 py-16 text-sm text-cocoa">
          <Spinner /> Preparing your preview…
        </div>
      ) : null}

      {error && !loading ? (
        <div className="card p-6">
          <Notice tone="error" title="We could not prepare this order">
            {error.message}
          </Notice>
          <div className="mt-4 flex flex-wrap gap-2">
            {error.code === "CART_EMPTY" ? (
              <Link href="/restaurants" className="btn-accent !px-4 !py-2.5 text-xs">
                Browse restaurants
              </Link>
            ) : (
              <Link href="/cart" className="btn-primary !px-4 !py-2.5 text-xs">
                Back to cart
              </Link>
            )}
            {error.code === "BUDGET_EXCEEDED" ? (
              <Link href="/profile" className="btn-ghost !px-4 !py-2 text-xs">
                Change budget in Profile
              </Link>
            ) : null}
            {["ALLERGEN_CONFLICT", "DIETARY_RESTRICTION", "RESTAURANT_CLOSED"].includes(error.code) ? (
              <Link href="/profile" className="btn-ghost !px-4 !py-2 text-xs">
                Review diet &amp; allergens
              </Link>
            ) : null}
            <button type="button" className="btn-ghost !px-4 !py-2 text-xs" onClick={() => void load()}>
              Try again
            </button>
          </div>
        </div>
      ) : null}

      {preview && !loading ? (
        <div className="space-y-4">
          <PreviewCard
            preview={preview}
            onPlaced={(order) => {
              router.push(`/orders/${order.id}/confirmation`);
            }}
          />
          <div className="card-soft flex items-start gap-3 p-4 text-xs leading-relaxed text-cocoa">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-saffron" aria-hidden />
            <div>
              <p className="font-semibold text-espresso">What happens when you confirm</p>
              <ul className="mt-1 list-disc space-y-1 pl-4">
                <li>The server re-checks your diet, allergens, budget and the restaurant&rsquo;s open status against the stored cart.</li>
                <li>The confirmation code is single-use, expires five minutes after it was created and is bound to this exact cart.</li>
                <li>Orders above ₹2,000 need the second confirmation box. Your delivery address is: {profile?.address || `${profile?.city || "your city"} (city centre)`}.</li>
                <li>If anything changed, nothing is charged and you will be asked to preview again.</li>
              </ul>
            </div>
          </div>
          <p className="flex items-center justify-center gap-1.5 text-[11px] text-cocoa/60">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden /> Totals include delivery fee and 5% tax. Prices in INR.
          </p>
        </div>
      ) : null}
    </div>
  );
}

export default function PreviewPage() {
  return (
    <SessionGate>
      <PreviewPageInner />
    </SessionGate>
  );
}
