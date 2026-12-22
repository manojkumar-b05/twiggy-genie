"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Check, Clock, KeyRound, Leaf, LogOut, MapPin, RefreshCw, ShieldCheck, Sparkles, Wallet } from "lucide-react";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { Notice, PageHeader, Spinner, cx } from "@/components/ui";
import { api, errorText, readStoredToken } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import type { Cart, Meta, Profile } from "@/lib/types";

const DIET_OPTIONS = [
  { value: "veg", label: "Vegetarian", hint: "No meat, fish or egg." },
  { value: "jain", label: "Jain", hint: "Vegetarian and Jain-friendly dishes only." },
  { value: "eggetarian", label: "Eggetarian", hint: "Vegetarian plus egg dishes." },
  { value: "nonveg", label: "Non-vegetarian", hint: "Everything on the menu." },
];

function ProfileInner() {
  const router = useRouter();
  const { token, profile, userId, expiresAt, refreshProfile, refreshCart, setCartCount, adoptToken, logout, ready } = useSession();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState("Bengaluru");
  const [budget, setBudget] = useState("");
  const [address, setAddress] = useState("");
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [confirmBudget, setConfirmBudget] = useState(false);
  const [synced, setSynced] = useState(false);
  const [saving, setSaving] = useState(false);
  const [busySession, setBusySession] = useState<"revoke" | "fresh" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [maskedToken, setMaskedToken] = useState("");

  useEffect(() => {
    setMaskedToken(readStoredToken() ? `${(readStoredToken() as string).slice(0, 10)}…${(readStoredToken() as string).slice(-4)}` : "");
    api<Meta>("/api/meta")
      .then(setMeta)
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (profile && !synced) {
      setDiet(profile.diet);
      setAllergens(profile.allergens || []);
      setCity(profile.city);
      setBudget(profile.budget !== null && profile.budget !== undefined ? String(profile.budget) : "");
      setAddress(profile.address || "");
      setLat(profile.lat !== null && profile.lat !== undefined ? String(profile.lat) : "");
      setLng(profile.lng !== null && profile.lng !== undefined ? String(profile.lng) : "");
      setSynced(true);
    }
  }, [profile, synced]);

  const allergenOptions = useMemo(
    () =>
      meta?.allergens || [
        { value: "dairy", label: "Dairy" },
        { value: "gluten", label: "Gluten" },
        { value: "peanut", label: "Peanut" },
        { value: "tree_nut", label: "Tree nut" },
        { value: "soy", label: "Soy" },
        { value: "shellfish", label: "Shellfish" },
        { value: "egg", label: "Egg" },
      ],
    [meta],
  );
  const cities = meta?.cities || ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];

  const parsedBudget = useMemo<number | null | "invalid">(() => {
    const raw = budget.trim();
    if (!raw) return null;
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0) return "invalid";
    return Math.round(n * 100) / 100;
  }, [budget]);

  const budgetChanged = Boolean(profile) && parsedBudget !== "invalid" && parsedBudget !== profile?.budget;
  const coordsState = useMemo<"none" | "ok" | "partial" | "invalid">(() => {
    const a = lat.trim();
    const b = lng.trim();
    if (!a && !b) return "none";
    if (!a || !b) return "partial";
    const la = Number(a);
    const ln = Number(b);
    if (!Number.isFinite(la) || !Number.isFinite(ln) || la < -90 || la > 90 || ln < -180 || ln > 180) return "invalid";
    return "ok";
  }, [lat, lng]);

  function toggleAllergen(value: string) {
    setAllergens((prev) => (prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value]));
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!token || !profile) return;
    setError(null);
    setSaved(null);
    setWarnings([]);
    if (parsedBudget === "invalid") {
      setError("Enter a budget above ₹0, or leave it empty for no cap.");
      return;
    }
    if (coordsState === "partial" || coordsState === "invalid") {
      setError("Enter both a valid latitude (−90 to 90) and longitude (−180 to 180), or leave both empty to use the city centre.");
      return;
    }
    if (budgetChanged && !confirmBudget) {
      setError("Budget changes need your explicit confirmation. Tick “I confirm this budget change” below.");
      return;
    }
    setSaving(true);
    try {
      const body: Record<string, unknown> = {
        diet,
        allergens,
        city,
        address: address.trim(),
        confirm_budget_change: budgetChanged ? true : false,
      };
      if (budgetChanged) body.budget = parsedBudget;
      if (coordsState === "ok") {
        body.lat = Number(lat);
        body.lng = Number(lng);
      }
      const res = await api<{ ok: true; profile: Profile; cart: Cart | null; cart_warnings: string[]; note: string }>("/api/profile", {
        method: "PATCH",
        token,
        body,
      });
      setWarnings(res.cart_warnings || []);
      setSaved(res.note || "Profile saved.");
      setConfirmBudget(false);
      setCartCount(res.cart?.item_count ?? 0);
      await refreshProfile();
      await refreshCart();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  async function revokeAndSignOut() {
    setBusySession("revoke");
    await logout(true);
    router.push("/");
  }

  async function freshSession() {
    if (!profile) return;
    setBusySession("fresh");
    setError(null);
    try {
      const res = await api<{ token: string; user_id: string; profile: Profile; expires_at?: string }>("/api/auth/session", {
        method: "POST",
        body: { diet: profile.diet, allergens: profile.allergens, city: profile.city, budget: profile.budget, address: profile.address },
      });
      adoptToken(res);
      setWarnings([]);
      setSaved("Started a fresh guest session with the same preferences. The old token was replaced in this browser.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusySession(null);
    }
  }

  if (!ready || !profile) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading your profile…
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        eyebrow="Profile"
        title="How Genie serves you"
        subtitle="These preferences are enforced on the server for every search, cart change, preview and order. Budget changes always need an explicit confirmation."
      />

      <div className="grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <form onSubmit={save} className="space-y-5">
          <section className="card p-5">
            <h2 className="mb-3 flex items-center gap-2 font-display text-xl font-semibold text-espresso">
              <Leaf className="h-4.5 w-4.5 text-emerald-700" aria-hidden /> Diet
            </h2>
            <div className="grid gap-2.5 sm:grid-cols-2" role="radiogroup" aria-label="Diet">
              {DIET_OPTIONS.map((opt) => {
                const active = diet === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setDiet(opt.value)}
                    className={cx(
                      "flex cursor-pointer items-start gap-2.5 rounded-2xl border p-3.5 text-left transition",
                      active ? "border-saffron bg-amber-50/80 ring-4 ring-saffron/15" : "border-amber-900/10 bg-parchment hover:border-amber-900/25",
                    )}
                  >
                    <span className={cx("mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border-2", active ? "border-saffron bg-saffron text-white" : "border-amber-900/25 bg-white")}>
                      {active ? <Check className="h-3 w-3" aria-hidden /> : null}
                    </span>
                    <span>
                      <span className="block text-sm font-semibold text-espresso">{opt.label}</span>
                      <span className="mt-0.5 block text-xs text-cocoa">{opt.hint}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          <section className="card p-5">
            <h2 className="mb-3 flex items-center gap-2 font-display text-xl font-semibold text-espresso">
              <ShieldCheck className="h-4.5 w-4.5 text-red-700" aria-hidden /> Allergens
            </h2>
            <div className="flex flex-wrap gap-2">
              {allergenOptions.map((a) => {
                const active = allergens.includes(a.value);
                return (
                  <button
                    key={a.value}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleAllergen(a.value)}
                    className={cx(
                      "inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-4 py-2 text-sm font-medium transition",
                      active ? "border-red-300 bg-red-50 text-red-800" : "border-amber-900/15 bg-parchment text-cocoa hover:border-amber-900/30",
                    )}
                  >
                    {active ? <Check className="h-3.5 w-3.5" aria-hidden /> : null}
                    {a.label}
                  </button>
                );
              })}
            </div>
          </section>

          <section className="card space-y-4 p-5">
            <h2 className="flex items-center gap-2 font-display text-xl font-semibold text-espresso">
              <MapPin className="h-4.5 w-4.5 text-saffron" aria-hidden /> Location &amp; delivery
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="p-city" className="mb-1.5 block text-sm font-semibold text-espresso">
                  City
                </label>
                <select id="p-city" className="input" value={city} onChange={(e) => setCity(e.target.value)}>
                  {(!cities.includes(city) ? [city, ...cities] : cities).map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="p-address" className="mb-1.5 block text-sm font-semibold text-espresso">
                  Delivery address (optional)
                </label>
                <input id="p-address" className="input" placeholder={`${city} (city centre)`} value={address} onChange={(e) => setAddress(e.target.value)} maxLength={255} />
              </div>
              <div>
                <label htmlFor="p-lat" className="mb-1.5 block text-sm font-semibold text-espresso">
                  Latitude (optional)
                </label>
                <input id="p-lat" className="input" inputMode="decimal" placeholder="e.g. 13.0827" value={lat} onChange={(e) => setLat(e.target.value.replace(/[^\d.\-]/g, ""))} />
              </div>
              <div>
                <label htmlFor="p-lng" className="mb-1.5 block text-sm font-semibold text-espresso">
                  Longitude (optional)
                </label>
                <input id="p-lng" className="input" inputMode="decimal" placeholder="e.g. 80.2707" value={lng} onChange={(e) => setLng(e.target.value.replace(/[^\d.\-]/g, ""))} />
              </div>
            </div>
            <p className="text-xs leading-relaxed text-cocoa/70">
              Leave coordinates empty to use the city centre for travel time. Saved coordinates refine the ETA (haversine distance at{" "}
              {meta ? meta.pricing.avg_speed_kmh : 24} km/h). There is no live GPS lookup.
            </p>
          </section>

          <section className="card p-5">
            <h2 className="flex items-center gap-2 font-display text-xl font-semibold text-espresso">
              <Wallet className="h-4.5 w-4.5 text-saffron" aria-hidden /> Order budget
            </h2>
            <div className="mt-3 grid gap-4 sm:grid-cols-[1fr_1.2fr] sm:items-start">
              <div>
                <label htmlFor="p-budget" className="mb-1.5 block text-sm font-semibold text-espresso">
                  Maximum order total
                </label>
                <div className="relative">
                  <span className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-sm text-cocoa/60">₹</span>
                  <input
                    id="p-budget"
                    className="input !pl-8"
                    inputMode="decimal"
                    placeholder="No cap"
                    value={budget}
                    onChange={(e) => {
                      setBudget(e.target.value.replace(/[^\d.]/g, ""));
                      setConfirmBudget(false);
                    }}
                  />
                </div>
                <p className="mt-1.5 text-xs text-cocoa/70">
                  Current: {profile.budget !== null && profile.budget !== undefined ? money(profile.budget) : "no cap"}
                </p>
              </div>
              <div>
                {budgetChanged ? (
                  <label className="flex cursor-pointer items-start gap-2.5 rounded-2xl border border-amber-300 bg-amber-50/80 p-3 text-sm text-amber-950">
                    <input type="checkbox" className="mt-0.5 h-4 w-4 accent-amber-600" checked={confirmBudget} onChange={(e) => setConfirmBudget(e.target.checked)} />
                    <span>
                      I confirm this budget change to <strong>{parsedBudget === null ? "no cap" : money(parsedBudget)}</strong>. Orders will be checked against it
                      immediately.
                    </span>
                  </label>
                ) : (
                  <p className="text-xs leading-relaxed text-cocoa/70">
                    Your budget is a hard cap on the order total including delivery fee and tax. Genie can never raise it; only you can, here.
                  </p>
                )}
              </div>
            </div>
          </section>

          {error ? (
            <Notice tone="error" title="Could not save changes">
              {error}
            </Notice>
          ) : null}
          {saved ? (
            <Notice tone="success" title="Saved">
              {saved}
            </Notice>
          ) : null}
          {warnings.length > 0 ? (
            <Notice tone="warning" title="Your current cart needs attention">
              <ul className="list-disc space-y-1 pl-4">
                {warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </Notice>
          ) : null}

          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn-accent !px-6 !py-3.5" disabled={saving}>
              {saving ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden />} Save profile
            </button>
            <Link href="/chat" className="btn-ghost !px-5 !py-3">
              Back to Genie
            </Link>
          </div>
        </form>

        {/* Session */}
        <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
          <section className="card p-5">
            <h2 className="flex items-center gap-2 font-display text-xl font-semibold text-espresso">
              <KeyRound className="h-4.5 w-4.5 text-saffron" aria-hidden /> This session
            </h2>
            <dl className="mt-3 space-y-2 text-xs">
              <div>
                <dt className="font-semibold uppercase tracking-wider text-cocoa/60">User id</dt>
                <dd className="mt-0.5 break-all font-mono text-espresso">{userId || "—"}</dd>
              </div>
              <div>
                <dt className="font-semibold uppercase tracking-wider text-cocoa/60">Bearer token</dt>
                <dd className="mt-0.5 break-all font-mono text-espresso">{maskedToken || "—"}</dd>
                <dd className="mt-0.5 text-cocoa/65">The server stores only a SHA-256 hash of this token.</dd>
              </div>
              <div>
                <dt className="font-semibold uppercase tracking-wider text-cocoa/60">Token expires</dt>
                <dd className="mt-0.5 flex items-center gap-1.5 text-espresso">
                  <Clock className="h-3.5 w-3.5 text-saffron" aria-hidden /> {expiresAt ? dateTime(expiresAt) : "—"}
                </dd>
              </div>
            </dl>

            <div className="mt-4 space-y-2">
              <button type="button" className="btn-ghost w-full !justify-start !px-4 !py-2.5 text-xs" onClick={() => void freshSession()} disabled={busySession !== null}>
                {busySession === "fresh" ? <Spinner /> : <RefreshCw className="h-3.5 w-3.5" aria-hidden />} Start a fresh guest session
              </button>
              <button type="button" className="btn-ghost w-full !justify-start !px-4 !py-2.5 text-xs text-red-700 hover:border-red-200 hover:bg-red-50" onClick={() => void revokeAndSignOut()} disabled={busySession !== null}>
                {busySession === "revoke" ? <Spinner /> : <LogOut className="h-3.5 w-3.5" aria-hidden />} Sign out &amp; revoke token
              </button>
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-cocoa/65">
              Starting fresh creates a new guest user (new cart and order history) with your current preferences. Revoking signs this browser out
              everywhere, including any MCP client that uses this token.
            </p>
          </section>

          <section className="card-soft p-4 text-xs leading-relaxed text-cocoa">
            <p className="font-semibold text-espresso">Using an external MCP client?</p>
            <p className="mt-1">
              Point it at <code className="rounded bg-white/70 px-1 py-0.5 font-mono">/mcp</code> on the backend with{" "}
              <code className="rounded bg-white/70 px-1 py-0.5 font-mono">Authorization: Bearer &lt;token&gt;</code>. Write your own client against{" "}
              <code className="rounded bg-white/70 px-1 py-0.5 font-mono">POST /api/eval/token</code> to get a token programmatically.
            </p>
          </section>
        </aside>
      </div>
    </div>
  );
}

export default function ProfilePage() {
  return (
    <SessionGate>
      <ProfileInner />
    </SessionGate>
  );
}
