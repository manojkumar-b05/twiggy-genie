"use client";

import type { ReactNode } from "react";
import { CircleAlert, Info, LoaderCircle, Star, TriangleAlert } from "lucide-react";
import { dietTone, money } from "@/lib/format";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle className={cx("animate-spin", className || "h-4 w-4")} aria-hidden />;
}

/** Indian veg / egg / non-veg mark: a small outlined square with a filled dot. */
export function VegMark({ vegType, className }: { vegType: string; className?: string }) {
  const tone = dietTone(vegType);
  const color = tone === "green" ? "border-emerald-600 text-emerald-600" : tone === "amber" ? "border-amber-500 text-amber-500" : "border-red-600 text-red-600";
  return (
    <span
      className={cx("inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] border-[1.5px] bg-white", color, className)}
      title={vegType === "veg" ? "Vegetarian" : vegType === "egg" ? "Contains egg" : "Non-vegetarian"}
      aria-label={vegType === "veg" ? "Vegetarian" : vegType === "egg" ? "Contains egg" : "Non-vegetarian"}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
    </span>
  );
}

export function Rating({ value, className }: { value: number; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1 text-xs font-semibold text-espresso", className)}>
      <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-hidden />
      {Number(value).toFixed(1)}
    </span>
  );
}

const PILL_TONES: Record<string, string> = {
  amber: "bg-amber-100 text-amber-900",
  green: "bg-emerald-100 text-emerald-900",
  red: "bg-red-100 text-red-800",
  stone: "bg-stone-200/80 text-stone-700",
  blue: "bg-sky-100 text-sky-900",
};

export function StatusPill({ label, tone = "stone", className }: { label: string; tone?: string; className?: string }) {
  return <span className={cx("chip", PILL_TONES[tone] || PILL_TONES.stone, className)}>{label}</span>;
}

export function Tag({ children, tone = "cream" }: { children: ReactNode; tone?: "cream" | "green" | "amber" | "red" | "outline" }) {
  const tones: Record<string, string> = {
    cream: "bg-cream-deep/80 text-cocoa",
    green: "bg-emerald-50 text-emerald-800 border border-emerald-200",
    amber: "bg-amber-50 text-amber-900 border border-amber-200",
    red: "bg-red-50 text-red-700 border border-red-200",
    outline: "border border-amber-900/15 text-cocoa",
  };
  return <span className={cx("chip font-medium", tones[tone])}>{children}</span>;
}

export function Notice({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: "info" | "error" | "warning" | "success";
  title?: string;
  children?: ReactNode;
  className?: string;
}) {
  const styles: Record<string, string> = {
    info: "border-sky-200 bg-sky-50/80 text-sky-950",
    error: "border-red-200 bg-red-50/90 text-red-900",
    warning: "border-amber-300 bg-amber-50/90 text-amber-950",
    success: "border-emerald-200 bg-emerald-50/90 text-emerald-950",
  };
  const Icon = tone === "error" ? CircleAlert : tone === "warning" ? TriangleAlert : tone === "success" ? Info : Info;
  return (
    <div className={cx("flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm leading-relaxed", styles[tone], className)} role={tone === "error" ? "alert" : "status"}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0">
        {title ? <p className="font-semibold">{title}</p> : null}
        {children ? <div className={cx(title && "mt-0.5", "break-words opacity-95")}>{children}</div> : null}
      </div>
    </div>
  );
}

export function PageHeader({
  eyebrow,
  title,
  subtitle,
  actions,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow ? <p className="eyebrow mb-2">{eyebrow}</p> : null}
        <h1 className="font-display text-3xl font-semibold tracking-tight text-espresso sm:text-4xl">{title}</h1>
        {subtitle ? <p className="mt-2 max-w-2xl text-sm leading-relaxed text-cocoa">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  children,
  action,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="card flex flex-col items-center px-6 py-12 text-center">
      {icon ? <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-amber-100 text-saffron">{icon}</div> : null}
      <h2 className="font-display text-2xl font-semibold text-espresso">{title}</h2>
      {children ? <div className="mt-2 max-w-md text-sm leading-relaxed text-cocoa">{children}</div> : null}
      {action ? <div className="mt-6">{action}</div> : null}
    </div>
  );
}

export function PriceRow({
  label,
  value,
  strong,
  muted,
}: {
  label: ReactNode;
  value: ReactNode;
  strong?: boolean;
  muted?: boolean;
}) {
  return (
    <div className={cx("flex items-center justify-between gap-4 py-1", strong ? "text-base font-semibold text-espresso" : muted ? "text-xs text-cocoa/80" : "text-sm text-cocoa")}>
      <span>{label}</span>
      <span className={cx(strong && "font-display text-lg")}>{value}</span>
    </div>
  );
}

export function Money({ value }: { value: number | null | undefined }) {
  return <>{money(value)}</>;
}

export function Toggle({
  checked,
  onChange,
  label,
  id,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  id?: string;
}) {
  return (
    <button
      type="button"
      id={id}
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="inline-flex cursor-pointer items-center gap-2.5 text-sm font-medium text-espresso"
    >
      <span className={cx("relative h-6 w-11 rounded-full transition", checked ? "bg-saffron" : "bg-stone-300")}>
        <span className={cx("absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all", checked ? "left-[22px]" : "left-0.5")} />
      </span>
      {label}
    </button>
  );
}
