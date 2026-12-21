export type Currency = "FLOWER" | "USD";

export type CategoryKey =
  | "all"
  | "resources"
  | "collectibles"
  | "wearables"
  | "buds"
  | "pets"
  | "economies";

export type SortKey =
  | "volume24h_desc"
  | "volume_desc"
  | "price_desc"
  | "price_asc"
  | "change24h_desc"
  | "change24h_asc"
  | "listings_desc"
  | "name_asc";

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
  };
  categories: Record<string, number>;
  items: MarketItem[];
}

export interface HistoryPoint {
  t: number; // unix seconds
  p: number; // FLOWER price
  u?: number | null; // USD price
}
