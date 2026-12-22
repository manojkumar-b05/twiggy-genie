"use client";

import { useCallback, useEffect, useState } from "react";
import { useSession } from "@/components/providers";
import { api, ApiError, errorText } from "@/lib/api";
import type { Cart, Dish } from "@/lib/types";

interface CartError {
  code: string;
  message: string;
}

/**
 * Cart line state for one restaurant's menu: existing quantities, add/update/remove calls
 * and the latest cart snapshot. All rules (diet, allergens, budget, closed restaurant)
 * are enforced by the server; failures surface as `error`.
 */
export function useDishCart(restaurantId: string) {
  const { token, setCartCount, refreshCart } = useSession();
  const [qtys, setQtys] = useState<Record<string, number>>({});
  const [cart, setCart] = useState<Cart | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<CartError | null>(null);

  const load = useCallback(async () => {
    const current = await refreshCart();
    setCart(current);
    if (current && current.restaurant?.id === restaurantId) {
      const next: Record<string, number> = {};
      for (const item of current.items) next[item.dish_id] = item.quantity;
      setQtys(next);
    } else {
      setQtys({});
    }
  }, [refreshCart, restaurantId]);

  useEffect(() => {
    void load();
  }, [load]);

  const setQuantity = useCallback(
    async (dish: Dish, quantity: number): Promise<boolean> => {
      if (!token) return false;
      if (quantity > 20) {
        setError({ code: "INVALID_QUANTITY", message: "The maximum quantity for one dish is 20." });
        return false;
      }
      setBusyId(dish.id);
      setError(null);
      try {
        let res: { ok: true; cart: Cart };
        if (quantity <= 0) {
          res = await api<{ ok: true; cart: Cart }>(`/api/cart/items/${dish.id}`, { method: "DELETE", token });
        } else if (qtys[dish.id]) {
          res = await api<{ ok: true; cart: Cart }>(`/api/cart/items/${dish.id}`, { method: "PATCH", token, body: { quantity } });
        } else {
          res = await api<{ ok: true; cart: Cart }>("/api/cart/items", {
            method: "POST",
            token,
            body: { restaurant_id: restaurantId, dish_id: dish.id, quantity },
          });
        }
        setCart(res.cart);
        setCartCount(res.cart.item_count || 0);
        const next: Record<string, number> = {};
        if (res.cart.restaurant?.id === restaurantId) {
          for (const item of res.cart.items) next[item.dish_id] = item.quantity;
        }
        setQtys(next);
        return true;
      } catch (err) {
        const code = err instanceof ApiError ? err.code : "";
        setError({ code, message: errorText(err) });
        return false;
      } finally {
        setBusyId(null);
      }
    },
    [token, qtys, restaurantId, setCartCount],
  );

  return { qtys, cart, busyId, error, setError, setQuantity, reload: load };
}
