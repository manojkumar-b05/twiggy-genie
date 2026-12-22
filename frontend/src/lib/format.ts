export function money(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `₹${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function loadLabel(diet: string | undefined | null): string {
  switch (diet) {
    case "veg":
      return "Vegetarian";
    case "jain":
      return "Jain";
    case "eggetarian":
      return "Eggetarian";
    case "nonveg":
      return "Non-vegetarian";
    default:
      return diet || "—";
  }
}

export function allergenLabel(value: string): string {
  const labels: Record<string, string> = {
    dairy: "Dairy",
    gluten: "Gluten",
    peanut: "Peanut",
    tree_nut: "Tree nut",
    soy: "Soy",
    shellfish: "Shellfish",
    egg: "Egg",
  };
  return labels[value] || value;
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const seconds = Math.max(0, Math.floor((Date.now() - then) / 1000));
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days} d ago`;
  return new Date(then).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function clockTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function statusTone(status: string): "amber" | "green" | "red" | "stone" | "blue" {
  switch (status) {
    case "delivered":
      return "green";
    case "cancelled":
      return "red";
    case "out_for_delivery":
    case "ready_for_pickup":
      return "blue";
    case "placed":
    case "confirmed":
    case "preparing":
      return "amber";
    default:
      return "stone";
  }
}

export function dietTone(vegType: string): "green" | "red" | "amber" {
  if (vegType === "veg") return "green";
  if (vegType === "egg") return "amber";
  return "red";
}
