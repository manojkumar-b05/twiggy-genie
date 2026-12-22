"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { ArrowRight, Check, Leaf, MapPin, ShieldCheck, Sparkles, Wallet } from "lucide-react";
import { useSession } from "@/components/providers";
import { Notice, PageHeader, Spinner, cx } from "@/components/ui";
import { api, ApiError, errorText } from "@/lib/api";
import type { Meta, Profile } from "@/lib/types";

const DIET_OPTIONS = [
  { value: "veg", label: "Vegetarian", hint: "No meat, fish or egg." },
  { value: "jain", label: "Jain", hint: "Vegetarian and Jain-friendly dishes only." },
  { value: "eggetarian", label: "Eggetarian", hint: "Vegetarian plus egg dishes." },
  { value: "nonveg", label: "Non-vegetarian", hint: "Everything on the menu." },
];

export default function OnboardingPage() {
  const router = useRouter();
  const { token, profile, adoptToken, refreshProfile, ready } = useSession();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState("Bengaluru");
  const [budget, setBudget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [prefilled, setPrefilled] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api<Meta>("/api/meta")
      .then((m) => {
        if (cancelled) return;
        setMeta(m);
        if (!prefilled) setCity((c) => (m.cities.includes(c) ? c : m.cities[0] || c));
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [prefilled]);

  // Prefill from an existing session so the page doubles as a quick edit form.
  useEffect(() => {
    if (profile && !prefilled) {
      setDiet(profile.diet);
      setAllergens(profile.allergens || []);
      setCity(profile.city);
      setBudget(profile.budget !== null && profile.budget !== undefined ? String(profile.budget) : "");
      setPrefilled(true);
    }
  }, [profile, prefilled]);

  const allergenOptions = useMemo(
    () => meta?.allergens || [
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

  function toggleAllergen(value: string) {
    setAllergens((prev) => (prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value]));
  }

  function parsedBudget(): number | null | "invalid" {
    const raw = budget.trim();
    if (!raw) return null;
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0) return "invalid";
    return Math.round(n * 100) / 100;
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const b = parsedBudget();
    if (b === "invalid") {
      setError("Enter a budget above ₹0, or leave it empty for no cap.");
      return;
    }
    setBusy(true);
    try {
      if (token && profile) {
        const budgetChanged = b !== profile.budget;
        const body: Record<string, unknown> = { diet, allergens, city, address: profile.address || "", confirm_budget_change: budgetChanged };
        if (b !== null) body.budget = b;
        else if (budgetChanged) body.budget = null;
        await api("/api/profile", { method: "PATCH", token, body });
        await refreshProfile();
        router.push("/chat");
      } else {
        const res = await api<{ token: string; user_id: string; profile: Profile; expires_at?: string }>("/api/auth/session", {
          method: "POST",
          body: { diet, allergens, city, budget: b, address: null },
        });
        adoptToken(res);
        router.push("/chat");
      }
    } catch (err) {
      setError(errorText(err));
      if (err instanceof ApiError && err.code === "UNAUTHORIZED") router.push("/onboarding");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        eyebrow="Taste profile"
        title={token && profile ? "Update how Genie serves you" : "Tell Genie how you eat"}
        subtitle="Your diet, allergens and budget are enforced on the server for every restaurant search, cart change, preview and order. You can change them later in Profile."
      />

      {!ready ? (
        <div className="flex items-center gap-2 py-16 text-sm text-cocoa">
          <Spinner /> Loading…
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-6">
          {token && profile ? (
            <Notice tone="info">
              You are editing your existing session ({profile.city}).{" "}
              <Link href="/profile" className="font-semibold underline">
                Open full profile
              </Link>{" "}
              to change your address, token or session.
            </Notice>
          ) : null}

          {/* Diet */}
          <section className="card p-5 sm:p-6">
            <div className="mb-4 flex items-center gap-2">
              <span className="flex h-9 w-9 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-700">
                <Leaf className="h-4.5 w-4.5" aria-hidden />
              </span>
              <div>
                <h2 className="font-display text-xl font-semibold text-espresso">Your diet</h2>
                <p className="text-xs text-cocoa">Choose one. The server rejects any dish that does not fit.</p>
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Diet">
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
                      "flex cursor-pointer items-start gap-3 rounded-2xl border p-4 text-left transition",
                      active ? "border-saffron bg-amber-50/80 ring-4 ring-saffron/15" : "border-amber-900/10 bg-parchment hover:border-amber-900/25",
                    )}
                  >
                    <span className={cx("mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border-2", active ? "border-saffron bg-saffron text-white" : "border-amber-900/25 bg-white")}>
                      {active ? <Check className="h-3 w-3" aria-hidden /> : null}
                    </span>
                    <span>
                      <span className="block text-sm font-semibold text-espresso">{opt.label}</span>
                      <span className="mt-0.5 block text-xs leading-relaxed text-cocoa">{opt.hint}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Allergens */}
          <section className="card p-5 sm:p-6">
            <div className="mb-4 flex items-center gap-2">
              <span className="flex h-9 w-9 items-center justify-center rounded-2xl bg-red-100 text-red-700">
                <ShieldCheck className="h-4.5 w-4.5" aria-hidden />
              </span>
              <div>
                <h2 className="font-display text-xl font-semibold text-espresso">Allergens to avoid</h2>
                <p className="text-xs text-cocoa">Select all that apply. Dishes containing them are blocked at every step.</p>
              </div>
            </div>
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
            {allergens.length > 0 ? (
              <p className="mt-3 text-xs text-cocoa/80">
                Avoiding: <span className="font-semibold text-espresso">{allergens.map((a) => allergenOptions.find((o) => o.value === a)?.label || a).join(", ")}</span>
              </p>
            ) : (
              <p className="mt-3 text-xs text-cocoa/70">No allergens selected.</p>
            )}
          </section>

          {/* City + budget */}
          <section className="card p-5 sm:p-6">
            <div className="grid gap-5 sm:grid-cols-2">
              <div>
                <label htmlFor="city" className="mb-2 flex items-center gap-2 text-sm font-semibold text-espresso">
                  <MapPin className="h-4 w-4 text-saffron" aria-hidden /> City
                </label>
                <select id="city" className="input" value={city} onChange={(e) => setCity(e.target.value)}>
                  {cities.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <p className="mt-1.5 text-xs text-cocoa/70">Used for discovery and delivery distance (city centre until you set an address).</p>
              </div>
              <div>
                <label htmlFor="budget" className="mb-2 flex items-center gap-2 text-sm font-semibold text-espresso">
                  <Wallet className="h-4 w-4 text-saffron" aria-hidden /> Order budget (optional)
                </label>
                <div className="relative">
                  <span className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-sm text-cocoa/60">₹</span>
                  <input
                    id="budget"
                    className="input !pl-8"
                    inputMode="decimal"
                    placeholder="No cap"
                    value={budget}
                    onChange={(e) => setBudget(e.target.value.replace(/[^\d.]/g, ""))}
                  />
                </div>
                <p className="mt-1.5 text-xs text-cocoa/70">A hard cap on the order total (items + delivery + tax). Genie never raises it on its own.</p>
              </div>
            </div>
          </section>

          {error ? <Notice tone="error" title="Could not save your profile">{error}</Notice> : null}

          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn-accent !px-6 !py-3.5" disabled={busy}>
              {busy ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden />}
              {token && profile ? "Save & continue to Genie" : "Create my session & meet Genie"}
              <ArrowRight className="h-4 w-4" aria-hidden />
            </button>
            <Link href="/restaurants" className="btn-ghost !px-5 !py-3">
              Just browse restaurants
            </Link>
          </div>
          <p className="text-xs leading-relaxed text-cocoa/70">
            This creates a guest session with a bearer token kept in this browser. The backend stores only a hash of the token.
            You can revoke it any time from Profile.
          </p>
        </form>
      )}
    </div>
  );
}
