import { api } from "./api";
import type { Order } from "./types";

export async function placeOrder(token: string, confirmationId: string, acknowledgeHighValue: boolean): Promise<Order> {
  const res = await api<{ ok: true; order: Order }>("/api/orders", {
    method: "POST",
    token,
    body: { confirmation_id: confirmationId, acknowledge_high_value: acknowledgeHighValue },
  });
  return res.order;
}

export function isTerminalOrder(status: string): boolean {
  return status === "delivered" || status === "cancelled";
}

export const ORDER_STEPS: { status: string; label: string }[] = [
  { status: "placed", label: "Placed" },
  { status: "confirmed", label: "Confirmed" },
  { status: "preparing", label: "Preparing" },
  { status: "ready_for_pickup", label: "Ready" },
  { status: "out_for_delivery", label: "On the way" },
  { status: "delivered", label: "Delivered" },
];
