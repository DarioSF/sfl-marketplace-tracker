import { useMemo, useState } from "react";
import {
  Flame,
  Info,
  Radar,
  ShieldCheck,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Zap,
} from "lucide-react";
import type { Currency, MarketItem } from "../types";
import {
  BUFF_CATEGORY_LIST,
  formatCompact,
  formatNumber,
  formatPriceShort,
  formatPriceValue,
  getCategoryMeta,
  getConfidenceMeta,
} from "../utils/format";
import { ItemImage } from "./ItemImage";

interface MarketRadarProps {
  items: MarketItem[];
  currency: Currency;
  flowerPriceUsd: number | null;
  onSelectItem: (item: MarketItem) => void;
}

const NFT_CATEGORIES = new Set(["collectibles", "wearables", "buds", "pets"]);

export function MarketRadar({
  items,
  currency,
  flowerPriceUsd,
  onSelectItem,
}: MarketRadarProps) {
  const [onlyBuffedBuy, setOnlyBuffedBuy] = useState(true);
  const [buffCatFilter, setBuffCatFilter] = useState<string>("all");
  const [minConfidence, setMinConfidence] = useState<"any" | "medium" | "high">("any");

  const passesConfidence = (item: MarketItem) => {
    const conf = item.radar?.confidence ?? "low";
    if (minConfidence === "high") return conf === "high";
    if (minConfidence === "medium") return conf === "high" || conf === "medium";
    return true;
  };

  // 1. Best NFTs to Buy (strong discount vs SMA30 / low percentile / negative Z-score)
  const bestBuyNfts = useMemo(() => {
    return items
      .filter((it) => {
        if (!NFT_CATEGORIES.has(it.category)) return false;
        if (it.radar?.signal !== "buy") return false;
        if (!passesConfidence(it)) return false;
        if (onlyBuffedBuy && !it.hasBuff) return false;
        if (
          buffCatFilter !== "all" &&
          !(it.buffCategories ?? []).includes(buffCatFilter)
        ) {
          return false;
        }
        return true;
      })
      .sort((a, b) => {
        const sa = a.radar?.score ?? 0;
        const sb = b.radar?.score ?? 0;
        if (sb !== sa) return sb - sa;
        return (a.radar?.vsSma30Pct ?? 0) - (b.radar?.vsSma30Pct ?? 0);
      })
      .slice(0, 24);
  }, [items, onlyBuffedBuy, buffCatFilter, minConfidence]);

  // 2. Resources in Sell Zone (price peak vs SMA30 / high percentile)
  const { sellResources, isResourceFallback } = useMemo(() => {
    const strict = items
      .filter(
        (it) =>
          it.category === "resources" &&
          it.radar?.signal === "sell" &&
          passesConfidence(it)
      )
      .sort((a, b) => (b.radar?.score ?? 0) - (a.radar?.score ?? 0));

    if (strict.length > 0) {
      return { sellResources: strict.slice(0, 18), isResourceFallback: false };
    }

    // If no resource hits the strict sell threshold right now, surface top elevated resources transparently
    const elevated = items
      .filter(
        (it) =>
          it.category === "resources" &&
          it.price !== null &&
          (it.radar?.vsSma30Pct ?? -999) > 0 &&
          (it.radar?.percentile ?? 0) >= 60 &&
          passesConfidence(it)
      )
      .sort((a, b) => (b.radar?.vsSma30Pct ?? 0) - (a.radar?.vsSma30Pct ?? 0))
      .slice(0, 12);

    return { sellResources: elevated, isResourceFallback: true };
  }, [items, minConfidence]);

  // 3. Overpriced NFTs (possible sell)
  const expensiveNfts = useMemo(() => {
    return items
      .filter(
        (it) =>
          NFT_CATEGORIES.has(it.category) &&
          it.radar?.signal === "sell" &&
          passesConfidence(it)
      )
      .sort((a, b) => {
        const sa = a.radar?.score ?? 0;
        const sb = b.radar?.score ?? 0;
        if (sb !== sa) return sb - sa;
        return (b.radar?.vsSma30Pct ?? 0) - (a.radar?.vsSma30Pct ?? 0);
      })
      .slice(0, 24);
  }, [items, minConfidence]);

  const convert = (val: number | null | undefined) => {
    if (val === null || val === undefined) return null;
    if (currency === "USD" && flowerPriceUsd !== null) return val * flowerPriceUsd;
    return val;
  };

  const renderRadarCard = (item: MarketItem, tone: "buy" | "sell") => {
    const catMeta = getCategoryMeta(item.category);
    const radar = item.radar;
    const confMeta = getConfidenceMeta(radar?.confidence);
    const pct = radar?.percentile ?? 50;

    return (
      <article
        key={item.key}
        className={`radar-card ${tone}`}
        onClick={() => onSelectItem(item)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onSelectItem(item);
          }
        }}
        role="button"
        tabIndex={0}
      >
        <div className="radar-card-top">
          <ItemImage
            src={item.image}
            fallbackSrc={item.fallbackImage}
            name={item.name}
            category={item.category}
            size="md"
          />
          <div className="radar-card-head">
            <div className="radar-card-pills">
              <span
                className="cat-pill sm"
                style={{ color: catMeta.color, background: catMeta.bg }}
              >
                {catMeta.label}
              </span>
              <span className={`conf-pill ${confMeta.className}`}>
                {confMeta.label}
              </span>
            </div>
            <h3 className="radar-card-title" title={item.name}>
              {item.name}
            </h3>
          </div>
        </div>

        {item.hasBuff && item.buffShort && (
          <div className="buff-badge card-buff" title={item.buffShort}>
            <Zap size={12} />
            <span>{item.buffShort}</span>
          </div>
        )}

        <div className="radar-price-strip">
          <div>
            <span className="mini-label">Actual</span>
            <div className="radar-price-main">
              {formatPriceShort(convert(item.price), currency)}
              {currency === "FLOWER" && <span className="card-unit"> FLW</span>}
            </div>
          </div>
          <div className="radar-price-right">
            <span className="mini-label">Media 30d</span>
            <div className="radar-sma-val">
              {formatPriceValue(convert(radar?.sma30), currency)}
            </div>
          </div>
        </div>

        <div className={`radar-reason ${tone}`}>
          {tone === "buy" ? <TrendingDown size={13} /> : <TrendingUp size={13} />}
          <span>{radar?.reason ?? "—"}</span>
        </div>

        <div className="percentile-bar-wrap" title={`Percentil histórico: ${pct}%`}>
          <div className="percentile-track">
            <div
              className={`percentile-marker ${tone}`}
              style={{ left: `${Math.max(2, Math.min(98, pct))}%` }}
            />
          </div>
          <div className="percentile-labels">
            <span>Mín {formatPriceShort(convert(radar?.periodMin), currency)}</span>
            <span>Z: {radar?.zScore !== null && radar?.zScore !== undefined ? radar.zScore.toFixed(2) : "—"}</span>
            <span>Máx {formatPriceShort(convert(radar?.periodMax), currency)}</span>
          </div>
        </div>

        <div className="radar-card-footer">
          <span>
            {formatNumber(item.listingCount, 0)} list · {formatNumber(item.offerCount, 0)} of
          </span>
          <span>
            Vol 24h: <strong>{formatCompact(item.volume24h)}</strong>
          </span>
        </div>
      </article>
    );
  };

  return (
    <section className="radar-view">
      <div className="radar-hero">
        <div className="radar-hero-text">
          <div className="radar-eyebrow">
            <Radar size={16} />
            <span>Radar de Mercado Estadístico</span>
          </div>
          <h1>Oportunidades de Compra y Venta</h1>
          <p>
            Señales automáticas calculadas sobre el histórico real de cada ítem comparando su
            precio actual frente a medias móviles (7d/30d), percentil histórico y Z-score.
          </p>
        </div>

        <div className="radar-hero-filters">
          <div className="conf-filter-group">
            <ShieldCheck size={15} />
            <select
              value={minConfidence}
              onChange={(e) => setMinConfidence(e.target.value as "any" | "medium" | "high")}
              aria-label="Confianza mínima de muestra"
            >
              <option value="any">Confianza: Todas</option>
              <option value="medium">Confianza: Media o Alta (≥10d)</option>
              <option value="high">Confianza: Solo Muestra Alta (≥25d)</option>
            </select>
          </div>
        </div>
      </div>

      {/* Block 1: Best NFTs to Buy */}
      <div className="radar-section">
        <div className="radar-section-head">
          <div>
            <h2 className="radar-section-title buy">
              <Sparkles size={19} />
              <span>1. Mejores NFTs para comprar</span>
              <span className="section-count">{bestBuyNfts.length}</span>
            </h2>
            <p className="radar-section-sub">
              NFTs con floor activo en descuento estadístico (percentil ≤ 20% y ≤ -12% vs media
              30d, o Z-score ≤ -1.2).
            </p>
          </div>

          <div className="radar-block-controls">
            <label className="toggle-chip active-accent">
              <input
                type="checkbox"
                checked={onlyBuffedBuy}
                onChange={(e) => setOnlyBuffedBuy(e.target.checked)}
              />
              <Zap size={14} />
              <span>Solo con bufo</span>
            </label>

            <select
              className="compact-select"
              value={buffCatFilter}
              onChange={(e) => setBuffCatFilter(e.target.value)}
              aria-label="Filtrar por tipo de bufo"
            >
              <option value="all">Todos los tipos de bufo</option>
              {BUFF_CATEGORY_LIST.map((bc) => (
                <option key={bc} value={bc}>
                  Bufo: {bc}
                </option>
              ))}
            </select>
          </div>
        </div>

        {bestBuyNfts.length === 0 ? (
          <div className="radar-empty">
            No hay NFTs que cumplan los filtros actuales en zona de compra fuerte. Prueba
            ampliando el filtro de tipo de bufo o desactivando "Solo con bufo".
          </div>
        ) : (
          <div className="radar-grid">
            {bestBuyNfts.map((it) => renderRadarCard(it, "buy"))}
          </div>
        )}
      </div>

      {/* Block 2: Resources in Sell Zone */}
      <div className="radar-section">
        <div className="radar-section-head">
          <div>
            <h2 className="radar-section-title sell">
              <Flame size={19} />
              <span>2. Recursos en momento de venta</span>
              <span className="section-count">{sellResources.length}</span>
            </h2>
            <p className="radar-section-sub">
              {isResourceFallback
                ? "Ningún recurso supera hoy el umbral estricto de sobreprecio (+15% / percentil ≥ 80%); mostramos los recursos mejor posicionados por encima de su media 30d."
                : "Recursos en picos altos frente a su media 30d (percentil ≥ 80% y ≥ +15%, o Z-score ≥ +1.5), ideales para liquidar stock."}
            </p>
          </div>
        </div>

        {sellResources.length === 0 ? (
          <div className="radar-empty">
            No hay recursos en zona elevada respecto a su media histórica en este momento.
          </div>
        ) : (
          <div className="radar-grid">
            {sellResources.map((it) => renderRadarCard(it, "sell"))}
          </div>
        )}
      </div>

      {/* Block 3: Expensive NFTs (Possible Sell) */}
      <div className="radar-section">
        <div className="radar-section-head">
          <div>
            <h2 className="radar-section-title sell">
              <TrendingUp size={19} />
              <span>3. NFTs muy caros (posible venta)</span>
              <span className="section-count">{expensiveNfts.length}</span>
            </h2>
            <p className="radar-section-sub">
              NFTs cotizando en zona alta respecto a su rango histórico (percentil ≥ 80% y ≥ +15%
              vs media 30d, o Z-score ≥ +1.5).
            </p>
          </div>
        </div>

        {expensiveNfts.length === 0 ? (
          <div className="radar-empty">
            No se detectaron NFTs en zona de sobreprecio con el nivel de confianza seleccionado.
          </div>
        ) : (
          <div className="radar-grid">
            {expensiveNfts.map((it) => renderRadarCard(it, "sell"))}
          </div>
        )}
      </div>

      <div className="radar-disclaimer">
        <Info size={16} />
        <p>
          <strong>Aviso estadístico:</strong> Las señales de Compra, Venta y Neutral son cálculos
          automáticos basados únicamente en el historial de precios y liquidez del marketplace
          (medias móviles SMA7/SMA30, percentil del periodo y Z-score). No constituyen
          asesoramiento financiero ni garantizan la evolución futura de los precios.
        </p>
      </div>
    </section>
  );
}
