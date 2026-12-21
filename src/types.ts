export type Currency = "FLOWER" | "USD";

export type ActiveTab = "marketplace" | "radar";

export type CategoryKey =
  | "all"
  | "resources"
  | "collectibles"
  | "wearables"
  | "buds"
  | "pets"
  | "economies";

export type SignalType = "buy" | "sell" | "neutral";
export type SignalFilter = "all" | SignalType;
export type ConfidenceLevel = "high" | "medium" | "low";

export type SortKey =
  | "volume24h_desc"
  | "volume_desc"
  | "price_desc"
  | "price_asc"
  | "change24h_desc"
  | "change24h_asc"
  | "discount_desc"
  | "listings_desc"
  | "name_asc";

export interface BuffEntry {
  hasBuff: boolean;
  shortLabel: string;
  details: string[];
  buffCategories: string[];
}

export interface BuffsCatalog {
  source: string;
  counts: {
    totalMappedKeys: number;
    collectibles: number;
    wearables: number;
    buds: number;
  };
  categories: Record<string, number>;
  byKey: Record<string, BuffEntry>;
  byName: Record<string, BuffEntry>;
}

export interface RadarMetrics {
  signal: SignalType;
  score: number;
  confidence: ConfidenceLevel;
  daysOfHistory: number;
  sma7: number | null;
  sma30: number | null;
  vsSma30Pct: number | null;
  percentile: number | null;
  zScore: number | null;
  periodMin: number | null;
  periodMax: number | null;
  reason: string;
}

export interface MarketItem {
  key: string;
  id: string;
  collection: string;
  category: Exclude<CategoryKey, "all"> | string;
  slug: string;
  historyPath: string;
  name: string;
  price: number | null;
  priceSource: "floor" | "lastSale" | "offer" | null;
  priceUsd: number | null;
  floor: number | null;
  bestOffer: number | null;
  latestSale: number | null;
  low: number | null;
  high: number | null;
  listingCount: number;
  offerCount: number;
  volume: number;
  trades: number;
  quantity: number;
  volume24h: number;
  trades24h: number;
  change24h: number | null;
  pointsCount: number;
  image: string;
  fallbackImage: string;
  hasBuff?: boolean;
  buffShort?: string | null;
  buffCategories?: string[];
  radar?: RadarMetrics;
}

export interface MarketSnapshot {
  updatedAt: string;
  updatedAtUnix: number;
  reportDate: string;
  flowerPriceUsd: number | null;
  totals: {
    volume: number;
    trades: number;
    volume24h: number;
    trades24h: number;
    activeListings: number;
    activeOffers: number;
    itemCount: number;
    buffedItemCount?: number;
    signals?: {
      buy: number;
      sell: number;
      neutral: number;
    };
  };
  categories: Record<string, number>;
  items: MarketItem[];
}

export interface HistoryPoint {
  t: number; // unix seconds
  p: number; // FLOWER price
  u?: number | null; // Historical USD price
}
