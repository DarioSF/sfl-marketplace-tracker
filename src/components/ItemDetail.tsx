import { useEffect, useState } from "react";
import {
  Activity,
  ArrowLeft,
  HandCoins,
  Layers,
  Radar,
  Sparkles,
  Tag,
  TrendingDown,
  TrendingUp,
  Zap,
} from "lucide-react";
import type { BuffEntry, Currency, HistoryPoint, MarketItem } from "../types";
import {
  formatChange,
  formatCompact,
  formatDateTime,
  formatNumber,
  formatPriceShort,
  formatPriceValue,
  getCategoryMeta,
  getConfidenceMeta,
  getSignalMeta,
} from "../utils/format";
import { ItemImage } from "./ItemImage";
import { PriceChart, type RangeKey } from "./PriceChart";

interface ItemDetailProps {
  item: MarketItem;
  buffEntry: BuffEntry | null;
  currency: Currency;
  onCurrencyChange: (c: Currency) => void;
  flowerPriceUsd: number | null;
  updatedAt: string;
  onBack: () => void;
}

export function ItemDetail({
  item,
  buffEntry,
  currency,
  onCurrencyChange,
  flowerPriceUsd,
  updatedAt,
  onBack,
}: ItemDetailProps) {
  const [points, setPoints] = useState<HistoryPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [range, setRange] = useState<RangeKey>("90d");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    fetch(`./${item.historyPath}`)
      .then((res) => {
        if (!res.ok) {
          if (res.status === 404) return [];
          throw new Error(`No se pudo cargar el histórico (HTTP ${res.status})`);
        }
        return res.json();
      })
      .then((data: HistoryPoint[]) => {
        if (!cancelled) {
          setPoints(Array.isArray(data) ? data : []);
          setLoading(false);
        }
      })
      .catch((err: Error) => {
        if (!cancelled) {
          setError(err.message || "Error al cargar el historial de precios");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [item.historyPath]);

  const catMeta = getCategoryMeta(item.category);
  const radar = item.radar;
  const sigMeta = getSignalMeta(radar?.signal);
  const confMeta = getConfidenceMeta(radar?.confidence);

  const convert = (val: number | null | undefined) => {
    if (val === null || val === undefined) return null;
    if (currency === "USD" && flowerPriceUsd !== null) return val * flowerPriceUsd;
    return val;
  };

  // Compute currency-aware 24h change when viewing in USD if historical USD points exist
  const displayChange24h = (() => {
    if (currency === "FLOWER" || points.length < 2) return item.change24h;
    const latest = points[points.length - 1];
    const latestUsd =
      latest.u !== undefined && latest.u !== null
        ? latest.u
        : flowerPriceUsd !== null
        ? latest.p * flowerPriceUsd
        : null;
    if (latestUsd === null || latestUsd <= 0) return item.change24h;
    const targetTs = latest.t - 86400;
    const candidates = points.filter(
      (pt) => pt.t >= latest.t - 48 * 3600 && pt.t <= latest.t - 12 * 3600
    );
    if (candidates.length === 0) return item.change24h;
    const closest = candidates.reduce((best, pt) =>
      Math.abs(pt.t - targetTs) < Math.abs(best.t - targetTs) ? pt : best
    );
    const refUsd =
      closest.u !== undefined && closest.u !== null
        ? closest.u
        : flowerPriceUsd !== null
        ? closest.p * flowerPriceUsd
        : null;
    if (refUsd === null || refUsd <= 0) return item.change24h;
    return Number((((latestUsd - refUsd) / refUsd) * 100).toFixed(2));
  })();

  const primaryVal = convert(item.price);
  const secondaryVal =
    item.price === null
      ? null
      : currency === "USD"
      ? formatPriceValue(item.price, "FLOWER")
      : flowerPriceUsd !== null
      ? formatPriceValue(item.price * flowerPriceUsd, "USD")
      : null;

  const spreadPct =
    item.floor !== null && item.bestOffer !== null && item.floor > 0
      ? ((item.floor - item.bestOffer) / item.floor) * 100
      : null;

  const hasBuff = Boolean(buffEntry?.hasBuff || item.hasBuff);
  const buffDetails =
    buffEntry?.details && buffEntry.details.length > 0
      ? buffEntry.details
      : item.buffShort
      ? [item.buffShort]
      : [];
  const buffCategories = buffEntry?.buffCategories ?? item.buffCategories ?? [];

  const recentSnapshots = [...points].reverse().slice(0, 10);
  const pct = radar?.percentile ?? 50;

  return (
    <section className="detail-view">
      <div className="detail-topbar">
        <button type="button" className="back-btn" onClick={onBack}>
          <ArrowLeft size={16} />
          <span>Volver</span>
        </button>
        <div className="detail-topbar-right">
          {radar && (
            <span className={`signal-pill ${sigMeta.className}`}>{sigMeta.label}</span>
          )}
          <span className="detail-id-chip">
            {item.collection} #{item.id}
          </span>
        </div>
      </div>

      <div className="detail-hero">
        <div className="detail-hero-left">
          <ItemImage
            src={item.image}
            fallbackSrc={item.fallbackImage}
            name={item.name}
            category={item.category}
            size="lg"
          />
          <div>
            <div className="detail-badges">
              <span
                className="cat-pill"
                style={{ color: catMeta.color, background: catMeta.bg }}
              >
                {catMeta.label}
              </span>
              {item.priceSource === "floor" && <span className="source-pill">Floor activo</span>}
              {item.priceSource === "lastSale" && (
                <span className="source-pill muted">Última venta</span>
              )}
              {item.priceSource === "offer" && (
                <span className="source-pill muted">Mejor oferta</span>
              )}
            </div>
            <h1 className="detail-title">{item.name}</h1>
            <p className="detail-updated">
              Último snapshot: {new Date(updatedAt).toLocaleString("es-ES")}
            </p>
          </div>
        </div>

        <div className="detail-hero-price">
          <div className="detail-price-label">
            {item.floor !== null ? "Precio Floor Actual" : "Precio de Referencia"}
          </div>
          <div className="detail-price-main">
            {formatPriceValue(primaryVal, currency)}
          </div>
          <div className="detail-price-meta">
            {secondaryVal && <span className="muted-val">{secondaryVal}</span>}
            {displayChange24h !== null && (
              <span
                className={`change-badge ${
                  displayChange24h > 0 ? "pos" : displayChange24h < 0 ? "neg" : "flat"
                }`}
              >
                {displayChange24h > 0 ? (
                  <TrendingUp size={13} />
                ) : displayChange24h < 0 ? (
                  <TrendingDown size={13} />
                ) : null}
                {formatChange(displayChange24h)} (24h {currency})
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Buffs + Radar Side-by-Side / Stacked Panels */}
      <div className={`detail-insights-grid ${hasBuff ? "two-col" : "one-col"}`}>
        {hasBuff && (
          <div className="buff-detail-card">
            <div className="buff-detail-head">
              <div className="buff-detail-title">
                <Zap size={17} />
                <h2>Bufos del NFT</h2>
              </div>
              <div className="buff-cat-pills">
                {buffCategories.map((c) => (
                  <span key={c} className="buff-cat-pill">
                    {c}
                  </span>
                ))}
              </div>
            </div>

            <ul className="buff-detail-list">
              {buffDetails.map((line, i) => (
                <li key={i}>
                  <Sparkles size={13} />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {radar && (
          <div className={`radar-detail-card ${sigMeta.className}`}>
            <div className="radar-detail-head">
              <div className="radar-detail-title">
                <Radar size={17} />
                <h2>Señal Estadística del Radar</h2>
              </div>
              <div className="radar-detail-badges">
                <span className={`signal-pill ${sigMeta.className}`}>{sigMeta.label}</span>
                <span className={`conf-pill ${confMeta.className}`}>
                  {confMeta.label} ({radar.daysOfHistory}d)
                </span>
              </div>
            </div>

            <p className="radar-detail-reason">{radar.reason}</p>

            <div className="radar-metrics-row">
              <div className="radar-metric">
                <span>Media 7d (SMA7)</span>
                <strong>{formatPriceValue(convert(radar.sma7), currency)}</strong>
              </div>
              <div className="radar-metric">
                <span>Media 30d (SMA30)</span>
                <strong>{formatPriceValue(convert(radar.sma30), currency)}</strong>
              </div>
              <div className="radar-metric">
                <span>Percentil periodo</span>
                <strong>
                  {radar.percentile !== null ? `${radar.percentile.toFixed(0)}%` : "—"}
                </strong>
              </div>
              <div className="radar-metric">
                <span>Z-score</span>
                <strong>{radar.zScore !== null ? radar.zScore.toFixed(2) : "—"}</strong>
              </div>
            </div>

            <div className="percentile-bar-wrap">
              <div className="percentile-track">
                <div
                  className={`percentile-marker ${radar.signal}`}
                  style={{ left: `${Math.max(2, Math.min(98, pct))}%` }}
                />
              </div>
              <div className="percentile-labels">
                <span>Mín: {formatPriceShort(convert(radar.periodMin), currency)}</span>
                <span>Posición actual en rango 90d</span>
                <span>Máx: {formatPriceShort(convert(radar.periodMax), currency)}</span>
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="detail-stats-grid">
        <div className="stat-card">
          <div className="stat-head">
            <Tag size={15} />
            <span>Floor / Listados</span>
          </div>
          <div className="stat-value">
            {formatPriceValue(convert(item.floor), currency)}
          </div>
          <div className="stat-sub">{formatNumber(item.listingCount, 0)} listados activos</div>
        </div>

        <div className="stat-card">
          <div className="stat-head">
            <HandCoins size={15} />
            <span>Mejor Oferta</span>
          </div>
          <div className="stat-value">
            {formatPriceValue(convert(item.bestOffer), currency)}
          </div>
          <div className="stat-sub">
            {formatNumber(item.offerCount, 0)} ofertas
            {spreadPct !== null ? ` · Spread ${spreadPct.toFixed(1)}%` : ""}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-head">
            <Activity size={15} />
            <span>Volumen 24h</span>
          </div>
          <div className="stat-value">
            {currency === "USD" && flowerPriceUsd !== null
              ? `$${formatCompact(item.volume24h * flowerPriceUsd)}`
              : `${formatCompact(item.volume24h)} FLOWER`}
          </div>
          <div className="stat-sub">
            {formatNumber(item.trades24h, 0)} operaciones hoy · Últ. venta:{" "}
            {formatPriceValue(convert(item.latestSale), currency)}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-head">
            <Layers size={15} />
            <span>Histórico Acumulado</span>
          </div>
          <div className="stat-value">
            {currency === "USD" && flowerPriceUsd !== null
              ? `$${formatCompact(item.volume * flowerPriceUsd)}`
              : `${formatCompact(item.volume)} FLOWER`}
          </div>
          <div className="stat-sub">
            {formatCompact(item.trades)} ventas totales · ATH{" "}
            {formatPriceValue(convert(item.high), currency)}
          </div>
        </div>
      </div>

      <PriceChart
        points={points}
        currency={currency}
        onCurrencyChange={onCurrencyChange}
        flowerPriceUsd={flowerPriceUsd}
        loading={loading}
        error={error}
        range={range}
        onRangeChange={setRange}
      />

      {recentSnapshots.length > 0 && (
        <div className="recent-table-card">
          <h3>Registros recientes del histórico</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Fecha (hora local)</th>
                  <th>Precio (FLOWER)</th>
                  <th>Precio (USD histórico)</th>
                </tr>
              </thead>
              <tbody>
                {recentSnapshots.map((pt) => {
                  const usd =
                    pt.u !== undefined && pt.u !== null
                      ? pt.u
                      : flowerPriceUsd !== null
                      ? pt.p * flowerPriceUsd
                      : null;
                  return (
                    <tr key={pt.t}>
                      <td>{formatDateTime(pt.t)}</td>
                      <td className="mono">{formatPriceValue(pt.p, "FLOWER")}</td>
                      <td className="mono">{formatPriceValue(usd, "USD")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
