import { useEffect, useState } from "react";
import { ArrowLeft, TrendingDown, TrendingUp, Activity, Layers, Tag, HandCoins } from "lucide-react";
import type { Currency, HistoryPoint, MarketItem } from "../types";
import {
  formatChange,
  formatCompact,
  formatDateTime,
  formatNumber,
  formatPriceValue,
  getCategoryMeta,
} from "../utils/format";
import { ItemImage } from "./ItemImage";
import { PriceChart, type RangeKey } from "./PriceChart";

interface ItemDetailProps {
  item: MarketItem;
  currency: Currency;
  flowerPriceUsd: number | null;
  updatedAt: string;
  onBack: () => void;
}

export function ItemDetail({
  item,
  currency,
  flowerPriceUsd,
  updatedAt,
  onBack,
}: ItemDetailProps) {
  const [points, setPoints] = useState<HistoryPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [range, setRange] = useState<RangeKey>("30d");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    const url = `./${item.historyPath}`;
    fetch(url)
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
  const convert = (val: number | null) => {
    if (val === null) return null;
    if (currency === "USD" && flowerPriceUsd !== null) return val * flowerPriceUsd;
    return val;
  };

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

  const recentSnapshots = [...points].reverse().slice(0, 8);

  return (
    <section className="detail-view">
      <div className="detail-topbar">
        <button type="button" className="back-btn" onClick={onBack}>
          <ArrowLeft size={16} />
          <span>Volver al Marketplace</span>
        </button>
        <span className="detail-id-chip">
          {item.collection} #{item.id}
        </span>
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
            {item.change24h !== null && (
              <span
                className={`change-badge ${
                  item.change24h > 0 ? "pos" : item.change24h < 0 ? "neg" : "flat"
                }`}
              >
                {item.change24h > 0 ? (
                  <TrendingUp size={13} />
                ) : item.change24h < 0 ? (
                  <TrendingDown size={13} />
                ) : null}
                {formatChange(item.change24h)} (24h)
              </span>
            )}
          </div>
        </div>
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
            {formatNumber(item.trades24h, 0)} operaciones hoy · Última venta:{" "}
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
                  <th>Precio (USD)</th>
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
