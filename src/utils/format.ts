import type { ConfidenceLevel, Currency, SignalType } from "../types";

export const CATEGORY_META: Record<
  string,
  { label: string; short: string; color: string; bg: string }
> = {
  all: { label: "Todos", short: "ALL", color: "#f5b82e", bg: "rgba(245, 184, 46, 0.14)" },
  resources: { label: "Resources", short: "RES", color: "#4ade80", bg: "rgba(74, 222, 128, 0.14)" },
  collectibles: { label: "Collectibles", short: "COL", color: "#fbbf24", bg: "rgba(251, 191, 36, 0.14)" },
  wearables: { label: "Wearables", short: "WRB", color: "#60a5fa", bg: "rgba(96, 165, 250, 0.14)" },
  buds: { label: "Buds", short: "BUD", color: "#f472b6", bg: "rgba(244, 114, 182, 0.14)" },
  pets: { label: "Pets", short: "PET", color: "#c084fc", bg: "rgba(192, 132, 252, 0.14)" },
  economies: { label: "Economies", short: "ECO", color: "#fb923c", bg: "rgba(251, 146, 60, 0.14)" },
};

export const BUFF_CATEGORY_LIST = [
  "Crops",
  "Fruits",
  "Resources",
  "Animals",
  "Cooking / XP",
  "Speed / Time",
  "Fishing",
  "Other",
] as const;

export function getCategoryMeta(cat: string) {
  return (
    CATEGORY_META[cat] ?? {
      label: cat.charAt(0).toUpperCase() + cat.slice(1),
      short: cat.slice(0, 3).toUpperCase(),
      color: "#cbd5e1",
      bg: "rgba(203, 213, 225, 0.14)",
    }
  );
}

export function getSignalMeta(signal: SignalType | undefined) {
  if (signal === "buy") {
    return {
      label: "Compra / Oportunidad",
      shortLabel: "Compra",
      className: "signal-buy",
    };
  }
  if (signal === "sell") {
    return {
      label: "Vender / Caro",
      shortLabel: "Venta",
      className: "signal-sell",
    };
  }
  return {
    label: "Neutral",
    shortLabel: "Neutral",
    className: "signal-neutral",
  };
}

export function getConfidenceMeta(level: ConfidenceLevel | undefined) {
  if (level === "high") return { label: "Muestra alta", className: "conf-high" };
  if (level === "medium") return { label: "Media", className: "conf-med" };
  return { label: "Pocos datos", className: "conf-low" };
}

export function formatNumber(val: number | null | undefined, maxDecimals = 2): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return new Intl.NumberFormat("es-ES", {
    maximumFractionDigits: maxDecimals,
  }).format(val);
}

export function formatCompact(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  if (Math.abs(val) >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
  if (Math.abs(val) >= 1_000) return `${(val / 1_000).toFixed(1)}K`;
  return formatNumber(val, val >= 10 ? 1 : 2);
}

export function formatPriceValue(val: number | null | undefined, currency: Currency): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  let decimals = 2;
  if (abs === 0) decimals = 2;
  else if (abs < 0.0001) decimals = 7;
  else if (abs < 0.001) decimals = 6;
  else if (abs < 0.01) decimals = 5;
  else if (abs < 1) decimals = 4;
  else if (abs < 100) decimals = 2;
  else decimals = 1;

  const formatted = val.toLocaleString("en-US", {
    minimumFractionDigits: abs >= 1 && abs < 100 ? 2 : 0,
    maximumFractionDigits: decimals,
  });

  return currency === "USD" ? `$${formatted}` : `${formatted} FLOWER`;
}

export function formatPriceShort(val: number | null | undefined, currency: Currency): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  let decimals = 2;
  if (abs === 0) decimals = 2;
  else if (abs < 0.0001) decimals = 6;
  else if (abs < 0.001) decimals = 5;
  else if (abs < 0.01) decimals = 5;
  else if (abs < 1) decimals = 4;
  else if (abs < 1000) decimals = 2;
  else decimals = 0;

  const formatted = val.toLocaleString("en-US", {
    maximumFractionDigits: decimals,
  });

  return currency === "USD" ? `$${formatted}` : formatted;
}

export function computeChartPrecision(values: number[]): { precision: number; minMove: number } {
  const positives = values.filter((v) => Number.isFinite(v) && v > 0);
  if (positives.length === 0) return { precision: 4, minMove: 0.0001 };
  const minVal = Math.min(...positives);
  if (minVal < 0.0001) return { precision: 7, minMove: 0.0000001 };
  if (minVal < 0.001) return { precision: 6, minMove: 0.000001 };
  if (minVal < 0.01) return { precision: 5, minMove: 0.00001 };
  if (minVal < 1) return { precision: 4, minMove: 0.0001 };
  return { precision: 2, minMove: 0.01 };
}

export function formatChange(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || !Number.isFinite(pct)) return "—";
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(2)}%`;
}

export function formatDateTime(unixSec: number): string {
  return new Date(unixSec * 1000).toLocaleString("es-ES", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatRelativeUpdate(isoDate: string): string {
  const ts = Date.parse(isoDate);
  if (Number.isNaN(ts)) return isoDate;
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (diffMin < 1) return "Hace instantes";
  if (diffMin < 60) return `Hace ${diffMin} min`;
  const diffHours = Math.round(diffMin / 60);
  if (diffHours < 24) return `Hace ${diffHours} h`;
  return new Date(ts).toLocaleDateString("es-ES", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
