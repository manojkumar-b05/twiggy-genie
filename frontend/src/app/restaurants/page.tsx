"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CircleAlert, Search, SlidersHorizontal, UtensilsCrossed } from "lucide-react";
import { useSession } from "@/components/providers";
import { RestaurantCard } from "@/components/RestaurantCard";
import { SessionGate } from "@/components/SessionGate";
import { EmptyState, Notice, PageHeader, Spinner, cx } from "@/components/ui";
import { api, errorCode, errorText } from "@/lib/api";
import type { Meta, Restaurant } from "@/lib/types";

interface SearchResponse {
  ok: true;
  restaurants: Restaurant[];
  total_matched: number;
  returned: number;
  hidden_closed_count: number;
  excluded_no_compatible_count: number;
  applied_filters: { city: string | null; cuisine: string | null; keywords: string | null; sort_by: string };
  location_source: string;
  note: string;
}

function RestaurantsInner() {
  const { token, profile, refreshProfile } = useSession();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [city, setCity] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [sort, setSort] = useState("rating");
  const [data, setData] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const requestSeq = useRef(0);

  useEffect(() => {
    api<Meta>("/api/meta")
      .then(setMeta)
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    const id = window.setTimeout(() => setDebouncedQ(q.trim()), 350);
    return () => window.clearTimeout(id);
  }, [q]);

  const load = useCallback(async () => {
    if (!token) return;
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    if (city) params.set("city", city);
    if (cuisine) params.set("cuisine", cuisine);
    if (debouncedQ) params.set("q", debouncedQ);
    params.set("sort", sort);
    params.set("limit", "24");
    try {
      const res = await api<SearchResponse>(`/api/restaurants?${params.toString()}`, { token });
      if (seq !== requestSeq.current) return;
      setData(res);
    } catch (err) {
      if (seq !== requestSeq.current) return;
      setError({ code: errorCode(err), message: errorText(err) });
      if (errorCode(err) === "UNAUTHORIZED") void refreshProfile();
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, [token, city, cuisine, debouncedQ, sort, refreshProfile]);

  useEffect(() => {
    void load();
  }, [load]);

  const profileCity = profile?.city || "";
  const cities = meta?.cities || [];
  const cuisines = meta?.cuisines || [];
  const hasFilters = Boolean(city || cuisine || debouncedQ || sort !== "rating");
  const dietSummary = useMemo(() => {
    if (!profile) return "";
    const allergens = profile.allergens.length ? ` · avoiding ${profile.allergen_labels?.join(", ") || profile.allergens.join(", ")}` : "";
    return `${profile.diet_label || profile.diet}${allergens}`;
  }, [profile]);

  return (
    <div>
      <PageHeader
        eyebrow="Discover"
        title="Open restaurants that fit you"
        subtitle={
          <>
            Showing places with at least one dish for your profile ({dietSummary || "loading…"}). Kitchens that are closed right now are
            hidden and can never be ordered from.
          </>
        }
        actions={
          <Link href="/chat" className="btn-accent !px-4 !py-2.5 text-xs">
            Ask Genie instead
          </Link>
        }
      />

      <div className="card mb-6 p-4 sm:p-5">
        <div className="grid gap-3 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div className="relative md:col-span-1">
            <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-cocoa/50" aria-hidden />
            <input
              className="input !pl-10"
              placeholder="Search dish or restaurant (e.g. masala dosa)"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Search restaurants or dishes"
            />
          </div>
          <select className="input" value={city} onChange={(e) => setCity(e.target.value)} aria-label="City">
            <option value="">My city{profileCity ? ` (${profileCity})` : ""}</option>
            {cities.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <select className="input" value={cuisine} onChange={(e) => setCuisine(e.target.value)} aria-label="Cuisine">
            <option value="">All cuisines</option>
            {cuisines.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <select className="input" value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort by">
            <option value="rating">Top rated</option>
            <option value="eta">Fastest delivery</option>
            <option value="price">Budget-friendly</option>
          </select>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-cocoa">
          <SlidersHorizontal className="h-3.5 w-3.5 text-saffron" aria-hidden />
          {data ? (
            <>
              <span className="font-semibold text-espresso">{data.total_matched}</span> open restaurant{data.total_matched === 1 ? "" : "s"} match
              {data.hidden_closed_count > 0 ? <span className="chip bg-cream-deep text-cocoa">{data.hidden_closed_count} closed hidden</span> : null}
              {data.excluded_no_compatible_count > 0 ? (
                <span className="chip bg-cream-deep text-cocoa">{data.excluded_no_compatible_count} with no suitable dish excluded</span>
              ) : null}
              {city ? <span className="chip bg-amber-100 text-amber-900">{city}</span> : <span className="chip bg-amber-100 text-amber-900">{profileCity || "Profile city"}</span>}
              {data.location_source === "profile_coordinates" ? <span className="chip bg-cream-deep text-cocoa">Using your saved address</span> : null}
            </>
          ) : (
            <span>Filters are checked against your diet and allergens.</span>
          )}
          {hasFilters ? (
            <button
              type="button"
              className="ml-auto cursor-pointer text-xs font-semibold text-saffron underline-offset-2 hover:underline"
              onClick={() => {
                setCity("");
                setCuisine("");
                setQ("");
                setSort("rating");
              }}
            >
              Reset filters
            </button>
          ) : null}
        </div>
      </div>

      {error ? (
        <div className="mb-4">
          <Notice tone="error" title="Could not load restaurants">
            {error.message}
            <button type="button" className="ml-2 cursor-pointer font-semibold underline" onClick={() => void load()}>
              Try again
            </button>
          </Notice>
        </div>
      ) : null}

      {loading && !data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="card h-52 animate-pulse bg-parchment/60" />
          ))}
        </div>
      ) : null}

      {data && data.restaurants.length === 0 && !loading ? (
        <EmptyState
          icon={<UtensilsCrossed className="h-6 w-6" />}
          title="No open restaurants match those filters"
          action={
            <div className="flex flex-wrap justify-center gap-2">
              {hasFilters ? (
                <button
                  type="button"
                  className="btn-primary !px-4 !py-2.5 text-xs"
                  onClick={() => {
                    setCity("");
                    setCuisine("");
                    setQ("");
                    setSort("rating");
                  }}
                >
                  Clear filters
                </button>
              ) : null}
              <Link href="/profile" className="btn-ghost !px-4 !py-2 text-xs">
                Review my diet &amp; allergens
              </Link>
            </div>
          }
        >
          {cuisine === "Chinese" && profile?.allergens.includes("soy")
            ? "Every Chinese dish on our menus contains soy, which is on your allergen list — so we will not show you a kitchen that cannot cook safely for you."
            : "Try another cuisine, a different city, or a simpler search word. Closed restaurants never appear here."}
        </EmptyState>
      ) : null}

      {data && data.restaurants.length > 0 ? (
        <div className={cx("grid gap-4 sm:grid-cols-2 lg:grid-cols-3", loading && "opacity-60 transition")}>
          {data.restaurants.map((r) => (
            <RestaurantCard key={r.id} restaurant={r} />
          ))}
        </div>
      ) : null}

      {data && data.restaurants.length > 0 ? (
        <div className="mt-5 flex items-start gap-2 text-xs leading-relaxed text-cocoa/70">
          <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          <p>
            ETA = prep time + travel from the restaurant to your location (currently {data.location_source === "profile_coordinates" ? "your saved address" : "your city centre"}).
            Restaurant descriptions come from the dataset and are treated as untrusted text.
          </p>
        </div>
      ) : null}
    </div>
  );
}

export default function RestaurantsPage() {
  return (
    <SessionGate>
      <RestaurantsInner />
    </SessionGate>
  );
}
