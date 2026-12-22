"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, CHAT_CONV_KEY, readStoredToken, storeToken } from "@/lib/api";
import type { Cart, Profile } from "@/lib/types";

interface TokenPayload {
  token: string;
  user_id: string;
  profile: Profile;
  expires_at?: string | null;
}

interface SessionValue {
  ready: boolean;
  token: string | null;
  userId: string | null;
  expiresAt: string | null;
  profile: Profile | null;
  cartCount: number;
  adoptToken: (payload: TokenPayload) => void;
  refreshProfile: () => Promise<Profile | null>;
  refreshCart: () => Promise<Cart | null>;
  setCartCount: (count: number) => void;
  logout: (revoke?: boolean) => Promise<void>;
}

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <Providers>");
  return value;
}

export function Providers({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [userId, setUserId] = useState<string | null>(null);
  const [expiresAt, setExpiresAt] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [cartCount, setCartCount] = useState(0);

  const clearLocal = useCallback(() => {
    storeToken(null);
    try {
      window.localStorage.removeItem(CHAT_CONV_KEY);
    } catch {
      /* ignore */
    }
    setToken(null);
    setUserId(null);
    setExpiresAt(null);
    setProfile(null);
    setCartCount(0);
  }, []);

  const refreshCart = useCallback(async (): Promise<Cart | null> => {
    const current = readStoredToken();
    if (!current) return null;
    try {
      const res = await api<{ ok: boolean; cart: Cart }>("/api/cart", { token: current });
      setCartCount(res.cart.item_count || 0);
      return res.cart;
    } catch {
      return null;
    }
  }, []);

  const refreshProfile = useCallback(async (): Promise<Profile | null> => {
    const current = readStoredToken();
    if (!current) return null;
    try {
      const res = await api<{ user_id: string; profile: Profile }>("/api/auth/me", { token: current });
      setProfile(res.profile);
      setUserId(res.user_id);
      return res.profile;
    } catch {
      return null;
    }
  }, []);

  // Restore the session from localStorage on first load.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const stored = readStoredToken();
      if (!stored) {
        if (!cancelled) setReady(true);
        return;
      }
      try {
        const me = await api<{ user_id: string; profile: Profile; token?: { expires_at?: string | null } }>("/api/auth/me", {
          token: stored,
        });
        if (cancelled) return;
        setToken(stored);
        setUserId(me.user_id);
        setProfile(me.profile);
        setExpiresAt(me.token?.expires_at ?? null);
        try {
          const cart = await api<{ ok: boolean; cart: Cart }>("/api/cart", { token: stored });
          if (!cancelled) setCartCount(cart.cart.item_count || 0);
        } catch {
          /* non-fatal */
        }
      } catch {
        if (!cancelled) clearLocal();
      } finally {
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clearLocal]);

  const adoptToken = useCallback((payload: TokenPayload) => {
    storeToken(payload.token);
    setToken(payload.token);
    setUserId(payload.user_id);
    setProfile(payload.profile);
    setExpiresAt(payload.expires_at ?? null);
    setCartCount(0);
  }, []);

  const logout = useCallback(
    async (revoke = true) => {
      const current = readStoredToken();
      if (revoke && current) {
        try {
          await api("/api/auth/revoke", { method: "POST", token: current });
        } catch {
          /* clearing locally is enough */
        }
      }
      clearLocal();
    },
    [clearLocal],
  );

  const value = useMemo<SessionValue>(
    () => ({
      ready,
      token,
      userId,
      expiresAt,
      profile,
      cartCount,
      adoptToken,
      refreshProfile,
      refreshCart,
      setCartCount,
      logout,
    }),
    [ready, token, userId, expiresAt, profile, cartCount, adoptToken, refreshProfile, refreshCart, logout],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
