import { useEffect, useMemo, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  createChart,
  type IChartApi,
  type UTCTimestamp,
} from "lightweight-charts";
import type { Currency, HistoryPoint } from "../types";
import { computeChartPrecision, formatChange, formatDateTime, formatPriceValue } from "../utils/format";

export type RangeKey = "24h" | "7d" | "30d" | "90d" | "all";

interface PriceChartProps {
  points: HistoryPoint[];
  currency: Currency;
  onCurrencyChange: (c: Currency) => void;
  flowerPriceUsd: number | null;
  loading: boolean;
  error: string | null;
  range: RangeKey;
  onRangeChange: (r: RangeKey) => void;
}

const RANGE_OPTIONS: { key: RangeKey; label: string; seconds: number | null }[] = [
  { key: "24h", label: "24h", seconds: 24 * 3600 },
  { key: "7d", label: "7d", seconds: 7 * 24 * 3600 },
  { key: "30d", label: "30d", seconds: 30 * 24 * 3600 },
  { key: "90d", label: "90d", seconds: 90 * 24 * 3600 },
  { key: "all", label: "Todo", seconds: null },
];

export function PriceChart({
  points,
  currency,
  onCurrencyChange,
  flowerPriceUsd,
  loading,
  error,
  range,
  onRangeChange,
}: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [hoverPoint, setHoverPoint] = useState<{
    time: number;
    flower: number;
    usd: number | null;
  } | null>(null);

  const normalizedPoints = useMemo(() => {
    const map = new Map<number, HistoryPoint>();
    for (const pt of points) {
      if (typeof pt.t === "number" && typeof pt.p === "number" && pt.p > 0) {
        map.set(Math.floor(pt.t), pt);
      }
    }
    return Array.from(map.values()).sort((a, b) => a.t - b.t);
  }, [points]);

  const filteredPoints = useMemo(() => {
    if (normalizedPoints.length === 0) return [];
    const opt = RANGE_OPTIONS.find((r) => r.key === range);
    if (!opt || opt.seconds === null) return normalizedPoints;

    const latestTs = normalizedPoints[normalizedPoints.length - 1].t;
    const cutoff = latestTs - opt.seconds;
    const inRange = normalizedPoints.filter((pt) => pt.t >= cutoff);

    if (inRange.length < 2 && normalizedPoints.length >= 2) {
      return normalizedPoints.slice(-2);
    }
    return inRange;
  }, [normalizedPoints, range]);

  const seriesData = useMemo(() => {
    return filteredPoints.map((pt) => {
      const usdVal =
        pt.u !== undefined && pt.u !== null
          ? pt.u
          : flowerPriceUsd !== null
          ? pt.p * flowerPriceUsd
          : null;
      const value = currency === "USD" && usdVal !== null ? usdVal : pt.p;
      return {
        time: pt.t as UTCTimestamp,
        value,
        flower: pt.p,
        usd: usdVal,
      };
    });
  }, [filteredPoints, currency, flowerPriceUsd]);

  const periodStats = useMemo(() => {
    if (seriesData.length === 0) return null;
    const vals = seriesData.map((d) => d.value);
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const first = seriesData[0].value;
    const last = seriesData[seriesData.length - 1].value;
    const pct = first > 0 ? ((last - first) / first) * 100 : null;
    return { min, max, first, last, pct, isUp: (pct ?? 0) >= 0 };
  }, [seriesData]);

  useEffect(() => {
    setHoverPoint(null);
  }, [currency, range]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || seriesData.length === 0) {
      if (chartRef.current) {
        chartRef.current.remove();
        chartRef.current = null;
      }
      return;
    }

    const isPositive = (periodStats?.pct ?? 0) >= 0;
    const lineColor = isPositive ? "#34d399" : "#f87171";
    const topColor = isPositive ? "rgba(52, 211, 153, 0.34)" : "rgba(248, 113, 113, 0.34)";
    const bottomColor = isPositive ? "rgba(52, 211, 153, 0.02)" : "rgba(248, 113, 113, 0.02)";

    const { precision, minMove } = computeChartPrecision(seriesData.map((d) => d.value));

    const chart = createChart(el, {
      width: el.clientWidth,
      height: 360,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#b8a995",
        fontFamily: "'Inter', system-ui, sans-serif",
        fontSize: 12,
      },
      grid: {
        vertLines: { color: "rgba(245, 184, 46, 0.06)" },
        horzLines: { color: "rgba(245, 184, 46, 0.08)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: "rgba(245, 184, 46, 0.45)",
          width: 1,
          labelBackgroundColor: "#30271e",
        },
        horzLine: {
          color: "rgba(245, 184, 46, 0.45)",
          width: 1,
          labelBackgroundColor: "#30271e",
        },
      },
      rightPriceScale: {
        borderColor: "rgba(245, 184, 46, 0.14)",
        scaleMargins: { top: 0.14, bottom: 0.12 },
      },
      timeScale: {
        borderColor: "rgba(245, 184, 46, 0.14)",
        timeVisible: true,
        secondsVisible: false,
      },
      handleScroll: { mouseWheel: true, pressedMouseMove: true },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
    });

    const areaSeries = chart.addAreaSeries({
      lineColor,
      topColor,
      bottomColor,
      lineWidth: 2,
      crosshairMarkerRadius: 5,
      crosshairMarkerBorderColor: "#14110e",
      crosshairMarkerBorderWidth: 2,
      priceFormat: {
        type: "price",
        precision,
        minMove,
      },
    });

    areaSeries.setData(seriesData.map((d) => ({ time: d.time, value: d.value })));
    chart.timeScale().fitContent();

    const lookup = new Map<number, { flower: number; usd: number | null }>();
    for (const d of seriesData) {
      lookup.set(Number(d.time), { flower: d.flower, usd: d.usd });
    }

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || typeof param.time !== "number") {
        setHoverPoint(null);
        return;
      }
      const match = lookup.get(param.time);
      if (match) {
        setHoverPoint({ time: param.time, flower: match.flower, usd: match.usd });
      }
    });

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        if (entry.contentRect.width > 0) {
          chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
        }
      }
    });
    observer.observe(el);
    chartRef.current = chart;

    return () => {
      observer.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [seriesData, periodStats?.pct]);

  const activePoint =
    hoverPoint ??
    (seriesData.length > 0
      ? {
          time: Number(seriesData[seriesData.length - 1].time),
          flower: seriesData[seriesData.length - 1].flower,
          usd: seriesData[seriesData.length - 1].usd,
        }
      : null);

  return (
    <div className="chart-panel">
      <div className="chart-toolbar">
        <div className="chart-readout">
          {activePoint ? (
            <>
              <div className="chart-readout-price">
                {currency === "USD" && activePoint.usd !== null
                  ? formatPriceValue(activePoint.usd, "USD")
                  : formatPriceValue(activePoint.flower, "FLOWER")}
                <span className="chart-readout-sub">
                  {currency === "USD"
                    ? formatPriceValue(activePoint.flower, "FLOWER")
                    : activePoint.usd !== null
                    ? formatPriceValue(activePoint.usd, "USD")
                    : ""}
                </span>
              </div>
              <div className="chart-readout-date">
                {hoverPoint ? "Punto seleccionado: " : "Último registro: "}
                {formatDateTime(activePoint.time)}
                {currency === "USD" && " · USD calculado con tipo de cambio histórico"}
              </div>
            </>
          ) : (
            <div className="chart-readout-date">Sin serie histórica disponible</div>
          )}
        </div>

        <div className="chart-controls-right">
          <div className="currency-toggle compact" role="group" aria-label="Moneda de la gráfica">
            <button
              type="button"
              className={currency === "FLOWER" ? "active" : ""}
              onClick={() => onCurrencyChange("FLOWER")}
            >
              FLOWER
            </button>
            <button
              type="button"
              className={currency === "USD" ? "active" : ""}
              disabled={flowerPriceUsd === null}
              onClick={() => onCurrencyChange("USD")}
            >
              USD
            </button>
          </div>

          <div className="range-pills" role="group" aria-label="Rango temporal">
            {RANGE_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                className={`range-pill ${range === opt.key ? "active" : ""}`}
                onClick={() => onRangeChange(opt.key)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {periodStats && (
        <div className="chart-period-strip">
          <span>
            Mínimo ({range}):{" "}
            <strong>{formatPriceValue(periodStats.min, currency)}</strong>
          </span>
          <span>
            Máximo ({range}):{" "}
            <strong>{formatPriceValue(periodStats.max, currency)}</strong>
          </span>
          <span>
            Variación ({range}):{" "}
            <strong className={periodStats.isUp ? "pos" : "neg"}>
              {formatChange(periodStats.pct)}
            </strong>
          </span>
          <span>
            Puntos: <strong>{seriesData.length}</strong>
          </span>
        </div>
      )}

      {!loading && !error && normalizedPoints.length > 0 && normalizedPoints.length <= 2 && (
        <div className="info-banner">
          Este ítem tiene actualmente {normalizedPoints.length}{" "}
          {normalizedPoints.length === 1 ? "punto registrado" : "puntos registrados"}. El histórico
          crecerá automáticamente con cada actualización programada por hora en GitHub Actions.
        </div>
      )}

      {loading && (
        <div className="chart-state">
          <div className="spinner" />
          <span>Cargando historial de precios...</span>
        </div>
      )}

      {!loading && error && (
        <div className="chart-state error">
          <span>{error}</span>
        </div>
      )}

      {!loading && !error && seriesData.length === 0 && (
        <div className="chart-state">
          <span>
            Aún no hay suficientes puntos de precio para este ítem. El recolector automático irá
            añadiendo datos en cuanto registre listados o ventas.
          </span>
        </div>
      )}

      <div
        ref={containerRef}
        className="chart-canvas"
        style={{ display: !loading && !error && seriesData.length > 0 ? "block" : "none" }}
      />
    </div>
  );
}
