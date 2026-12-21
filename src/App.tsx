import { useEffect, useMemo, useRef, useState } from "react";
import {
  Search,
  SlidersHorizontal,
  TrendingDown,
  TrendingUp,
  Clock,
  Sparkles,
  X,
  BarChart3,
  Coins,
} from "lucide-react";
import type { CategoryKey, Currency, MarketItem, MarketSnapshot, SortKey } from "./types";
import {
  CATEGORY_META,
  formatChange,
  formatCompact,
  formatNumber,
  formatPriceShort,
  formatPriceValue,
  formatRelativeUpdate,
  getCategoryMeta,
} from "./utils/format";
import { ItemImage } from "./components/ItemImage";
import { ItemDetail } from "./components/ItemDetail";

const PAGE_SIZE = 48;

const CATEGORY_ORDER: CategoryKey[] = [
  "all",
  "resources",
  "collectibles",
  "wearables",
  "buds",
  "pets",
  "economies",
];

function parseItemSlugFromHash(hash: string): string | null {
  const m = hash.match(/^#\/item\/(.+)$/);
  if (!m) return null;
  try {
    return decodeURIComponent(m[1]).replace(/\/+$/, "");
  } catch {
    return m[1];
  }
}

export function App() {
  const [snapshot, setSnapshot] = useState<MarketSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [currency, setCurrency] = useState<Currency>("FLOWER");
  const [category, setCategory] = useState<CategoryKey>("all");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortKey>("volume24h_desc");
  const [onlyListed, setOnlyListed] = useState(true);
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(() =>
    parseItemSlugFromHash(window.location.hash)
  );

  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    fetch("./data/market.json")
      .then((res) => {
        if (!res.ok) throw new Error(`No se pudo cargar market.json (HTTP ${res.status})`);
        return res.json();
      })
      .then((data: MarketSnapshot) => {
        setSnapshot(data);
        setLoading(false);
      })
      .catch((err: Error) => {
        setError(err.message || "Error al cargar los datos del marketplace");
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    const onHashChange = () => {
      setSelectedSlug(parseItemSlugFromHash(window.location.hash));
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.key === "/" &&
        !selectedSlug &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "SELECT"
      ) {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedSlug]);

  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [category, search, sort, onlyListed]);

  const itemBySlug = useMemo(() => {
    const map = new Map<string, MarketItem>();
    if (!snapshot) return map;
    for (const item of snapshot.items) {
      map.set(item.slug, item);
      map.set(item.key, item);
    }
    return map;
  }, [snapshot]);

  const selectedItem = selectedSlug ? itemBySlug.get(selectedSlug) ?? null : null;

  const filteredItems = useMemo(() => {
    if (!snapshot) return [];
    const q = search.trim().toLowerCase();

    const list = snapshot.items.filter((item) => {
      if (category !== "all" && item.category !== category) return false;
      if (onlyListed && item.floor === null && item.listingCount === 0) return false;
      if (q) {
        const hay = `${item.name} ${item.id} ${item.category} ${item.key}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sorted = [...list];
    sorted.sort((a, b) => {
      switch (sort) {
        case "volume24h_desc":
          return b.volume24h - a.volume24h || b.volume - a.volume;
        case "volume_desc":
          return b.volume - a.volume;
        case "price_desc": {
          const pa = a.price ?? -1;
          const pb = b.price ?? -1;
          return pb - pa;
        }
        case "price_asc": {
          const pa = a.price ?? Number.POSITIVE_INFINITY;
          const pb = b.price ?? Number.POSITIVE_INFINITY;
          return pa - pb;
        }
        case "change24h_desc": {
          const ca = a.change24h ?? Number.NEGATIVE_INFINITY;
          const cb = b.change24h ?? Number.NEGATIVE_INFINITY;
          return cb - ca;
        }
        case "change24h_asc": {
          const ca = a.change24h ?? Number.POSITIVE_INFINITY;
          const cb = b.change24h ?? Number.POSITIVE_INFINITY;
          return ca - cb;
        }
        case "listings_desc":
          return b.listingCount - a.listingCount || b.volume24h - a.volume24h;
        case "name_asc":
          return a.name.localeCompare(b.name);
        default:
          return 0;
      }
    });

    return sorted;
  }, [snapshot, category, search, sort, onlyListed]);

  const visibleItems = useMemo(
    () => filteredItems.slice(0, visibleCount),
    [filteredItems, visibleCount]
  );

  const openItem = (item: MarketItem) => {
    window.location.hash = `#/item/${encodeURIComponent(item.slug).replace(/%2F/g, "/")}`;
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const closeItem = () => {
    window.location.hash = "#/";
    setSelectedSlug(null);
  };

  const flowerUsd = snapshot?.flowerPriceUsd ?? null;

  const getDisplayPrice = (item: MarketItem) => {
    if (item.price === null) return null;
    if (currency === "USD" && flowerUsd !== null) return item.price * flowerUsd;
    return item.price;
  };

  const getSecondaryPrice = (item: MarketItem) => {
    if (item.price === null) return "";
    if (currency === "USD") return formatPriceValue(item.price, "FLOWER");
    if (flowerUsd !== null) return formatPriceValue(item.price * flowerUsd, "USD");
    return "";
  };

  return (
    <div className="app-shell">
      <header className="site-header">
        <div className="container header-inner">
          <button type="button" className="brand" onClick={closeItem}>
            <span className="brand-emblem" aria-hidden="true">
              🌻
            </span>
            <div className="brand-text">
              <span className="brand-title">Sunflower Land Market</span>
              <span className="brand-sub">Precios en vivo e histórico interactivo</span>
            </div>
          </button>

          <div className="header-right">
            {flowerUsd !== null && (
              <div className="ticker-pill" title="Precio actual de 1 FLOWER en USD">
                <Coins size={14} />
                <span>1 FLOWER</span>
                <strong>${flowerUsd.toFixed(4)}</strong>
              </div>
            )}

            <div className="currency-toggle" role="group" aria-label="Moneda">
              <button
                type="button"
                className={currency === "FLOWER" ? "active" : ""}
                onClick={() => setCurrency("FLOWER")}
              >
                FLOWER
              </button>
              <button
                type="button"
                className={currency === "USD" ? "active" : ""}
                disabled={flowerUsd === null}
                onClick={() => setCurrency("USD")}
              >
                USD
              </button>
            </div>
          </div>
        </div>
      </header>

      <main className="container main-content">
        {loading && (
          <div className="page-state">
            <div className="spinner lg" />
            <p>Cargando snapshot del Marketplace de Sunflower Land...</p>
          </div>
        )}

        {!loading && error && (
          <div className="page-state error">
            <h2>No se pudieron cargar los datos</h2>
            <p>{error}</p>
          </div>
        )}

        {!loading && !error && snapshot && selectedItem && (
          <ItemDetail
            item={selectedItem}
            currency={currency}
            flowerPriceUsd={flowerUsd}
            updatedAt={snapshot.updatedAt}
            onBack={closeItem}
          />
        )}

        {!loading && !error && snapshot && !selectedItem && (
          <>
            <section className="kpi-bar" aria-label="Resumen del mercado">
              <div className="kpi-card">
                <span className="kpi-label">Ítems rastreados</span>
                <strong className="kpi-value">
                  {formatNumber(snapshot.totals.itemCount, 0)}
                </strong>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Volumen 24h</span>
                <strong className="kpi-value">
                  {currency === "USD" && flowerUsd !== null
                    ? `$${formatCompact(snapshot.totals.volume24h * flowerUsd)}`
                    : `${formatCompact(snapshot.totals.volume24h)} FLOWER`}
                </strong>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Listados / Ofertas</span>
                <strong className="kpi-value">
                  {formatCompact(snapshot.totals.activeListings)}{" "}
                  <span className="kpi-sep">/</span>{" "}
                  {formatCompact(snapshot.totals.activeOffers)}
                </strong>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Actualizado</span>
                <strong className="kpi-value kpi-time">
                  <Clock size={14} />
                  {formatRelativeUpdate(snapshot.updatedAt)}
                </strong>
              </div>
            </section>

            <section className="controls-panel">
              <div className="search-row">
                <div className="search-box">
                  <Search size={17} className="search-icon" />
                  <input
                    ref={searchInputRef}
                    type="search"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Buscar ítem por nombre o ID (ej. Wood, Kuebiko, Bud #12)..."
                    aria-label="Buscar ítem"
                  />
                  {search && (
                    <button
                      type="button"
                      className="clear-btn"
                      onClick={() => setSearch("")}
                      aria-label="Limpiar búsqueda"
                    >
                      <X size={15} />
                    </button>
                  )}
                </div>

                <div className="sort-group">
                  <SlidersHorizontal size={15} />
                  <select
                    value={sort}
                    onChange={(e) => setSort(e.target.value as SortKey)}
                    aria-label="Ordenar ítems"
                  >
                    <option value="volume24h_desc">Volumen 24h (mayor)</option>
                    <option value="volume_desc">Volumen total (mayor)</option>
                    <option value="price_desc">Precio (mayor a menor)</option>
                    <option value="price_asc">Precio (menor a mayor)</option>
                    <option value="change24h_desc">Subida 24h (%)</option>
                    <option value="change24h_asc">Bajada 24h (%)</option>
                    <option value="listings_desc">Más listados activos</option>
                    <option value="name_asc">Nombre (A–Z)</option>
                  </select>
                </div>

                <label className="toggle-chip">
                  <input
                    type="checkbox"
                    checked={onlyListed}
                    onChange={(e) => setOnlyListed(e.target.checked)}
                  />
                  <span>Solo con floor activo</span>
                </label>
              </div>

              <div className="category-tabs" role="tablist" aria-label="Categorías">
                {CATEGORY_ORDER.map((key) => {
                  const count =
                    key === "all"
                      ? snapshot.totals.itemCount
                      : snapshot.categories[key] ?? 0;
                  if (key !== "all" && count === 0) return null;
                  const meta = CATEGORY_META[key] ?? getCategoryMeta(key);
                  return (
                    <button
                      key={key}
                      type="button"
                      role="tab"
                      aria-selected={category === key}
                      className={`cat-tab ${category === key ? "active" : ""}`}
                      onClick={() => setCategory(key)}
                    >
                      <span
                        className="cat-dot"
                        style={{ backgroundColor: meta.color }}
                      />
                      <span>{meta.label}</span>
                      <span className="cat-count">{formatNumber(count, 0)}</span>
                    </button>
                  );
                })}
              </div>
            </section>

            <div className="results-bar">
              <span>
                Mostrando <strong>{formatNumber(visibleItems.length, 0)}</strong> de{" "}
                <strong>{formatNumber(filteredItems.length, 0)}</strong> ítems
              </span>
              <span className="hint-chart">
                <BarChart3 size={14} /> Haz clic en cualquier ítem para abrir su gráfica histórica
              </span>
            </div>

            {filteredItems.length === 0 ? (
              <div className="empty-state">
                <Sparkles size={28} />
                <h3>No se encontraron ítems</h3>
                <p>Prueba cambiando el filtro de categoría, el texto de búsqueda o desactivando "Solo con floor activo".</p>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setSearch("");
                    setCategory("all");
                    setOnlyListed(false);
                  }}
                >
                  Restablecer filtros
                </button>
              </div>
            ) : (
              <>
                <div className="market-grid">
                  {visibleItems.map((item) => {
                    const catMeta = getCategoryMeta(item.category);
                    const displayPrice = getDisplayPrice(item);
                    const secondary = getSecondaryPrice(item);

                    return (
                      <article
                        key={item.key}
                        className="item-card"
                        onClick={() => openItem(item)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            openItem(item);
                          }
                        }}
                        role="button"
                        tabIndex={0}
                      >
                        <div className="card-top">
                          <ItemImage
                            src={item.image}
                            fallbackSrc={item.fallbackImage}
                            name={item.name}
                            category={item.category}
                            size="md"
                          />
                          <div className="card-head-meta">
                            <span
                              className="cat-pill sm"
                              style={{ color: catMeta.color, background: catMeta.bg }}
                            >
                              {catMeta.label}
                            </span>
                            {item.change24h !== null ? (
                              <span
                                className={`change-badge sm ${
                                  item.change24h > 0
                                    ? "pos"
                                    : item.change24h < 0
                                    ? "neg"
                                    : "flat"
                                }`}
                              >
                                {item.change24h > 0 ? (
                                  <TrendingUp size={11} />
                                ) : item.change24h < 0 ? (
                                  <TrendingDown size={11} />
                                ) : null}
                                {formatChange(item.change24h)}
                              </span>
                            ) : (
                              <span className="change-badge sm flat">—</span>
                            )}
                          </div>
                        </div>

                        <h2 className="card-title" title={item.name}>
                          {item.name}
                        </h2>

                        <div className="card-price-block">
                          <div className="card-price-row">
                            <span className="card-price-val">
                              {formatPriceShort(displayPrice, currency)}
                            </span>
                            {currency === "FLOWER" && displayPrice !== null && (
                              <span className="card-unit">FLOWER</span>
                            )}
                          </div>
                          <div className="card-price-sub">
                            <span>{secondary || "Sin cotización"}</span>
                            {item.priceSource === "lastSale" && (
                              <span className="tag-mini">Últ. venta</span>
                            )}
                            {item.priceSource === "offer" && (
                              <span className="tag-mini">Oferta</span>
                            )}
                          </div>
                        </div>

                        <div className="card-footer">
                          <span title="Listados / Ofertas activas">
                            {formatNumber(item.listingCount, 0)} list ·{" "}
                            {formatNumber(item.offerCount, 0)} of
                          </span>
                          <span title="Volumen 24h en FLOWER">
                            Vol 24h:{" "}
                            <strong>
                              {item.volume24h > 0 ? formatCompact(item.volume24h) : "0"}
                            </strong>
                          </span>
                        </div>
                      </article>
                    );
                  })}
                </div>

                {visibleCount < filteredItems.length && (
                  <div className="load-more-wrap">
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={() => setVisibleCount((c) => c + PAGE_SIZE)}
                    >
                      Mostrar más ítems ({formatNumber(filteredItems.length - visibleCount, 0)}{" "}
                      restantes)
                    </button>
                  </div>
                )}
              </>
            )}
          </>
        )}
      </main>

      <footer className="site-footer">
        <div className="container footer-inner">
          <span>
            Datos oficiales de la API comunitaria de Sunflower Land · Actualización automática cada
            hora vía GitHub Actions
          </span>
          {snapshot && <span>Reporte UTC: {snapshot.reportDate}</span>}
        </div>
      </footer>
    </div>
  );
}
export default App;
