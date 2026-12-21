# Sunflower Land Marketplace Tracker

Réplica estática y 100% gratuita del Marketplace de **Sunflower Land** con bufos oficiales de NFTs, historial de precios interactivo a largo plazo (en `FLOWER` y `USD` histórico real) y un **Radar de Mercado** estadístico, desplegada en GitHub Pages y actualizada automáticamente cada hora mediante GitHub Actions.

## Características

- **Snapshot completo del mercado**: más de 3.300 ítems entre *Resources*, *Collectibles*, *Wearables*, *Buds*, *Pets* y *Economies*.
- **Bufos oficiales de NFTs (`public/data/buffs.json`)**: sincronizados desde el repositorio oficial `sunflower-land/sunflower-land` (Collectibles, Wearables y Buds), con badges en tarjetas, ficha detallada de efectos, interruptor rápido *"Solo con bufo"* y subfiltro por tipo de bufo (`Crops`, `Fruits`, `Resources`, `Animals`, `Cooking / XP`, `Speed / Time`, `Fishing`, `Other`).
- **Gráficas interactivas con histórico a largo plazo**: impulsadas por TradingView Lightweight Charts, carga bajo demanda desde `data/history/<categoria>/<id>.json`, rangos `24h`, `7d`, `30d`, `90d` y `Todo`, y retención de hasta 365 días (detalle horario en los últimos 30 días y compactación diaria a partir de 30 días).
- **Cambio instantáneo `FLOWER` ↔ `USD`**: selector sincronizado en la cabecera y sobre la gráfica (persistido en `localStorage`), usando tipos de cambio históricos reales `FLOWER/USD` por fecha (CoinGecko + GeckoTerminal + tasa en vivo de la API oficial).
- **Oportunidades / Radar de Mercado**: calcula `SMA7`, `SMA30`, `% vs media 30d`, percentil del periodo, `Z-score` y nivel de confianza de la muestra para clasificar cada ítem en **Compra / Oportunidad**, **Vender / Caro** o **Neutral**, con 3 bloques dedicados (Mejores NFTs para comprar, Recursos en momento de venta y NFTs muy caros).

## Arquitectura y scripts

- `scripts/sync_buffs.py`: genera `public/data/buffs.json` a partir de las definiciones oficiales de Sunflower Land.
- `scripts/backfill_history.py`: precarga histórico diario antiguo respetando rate limits y alinea cada punto con la serie histórica real de `FLOWER/USD` (`public/data/flower_usd_history.json`).
- `scripts/fetch_market.py`: consulta `GET https://api.sunflower-land.com/community/data?type=marketplaceActivity` con la cabecera `x-api-key` (`SFL_API_KEY` en GitHub Actions Secrets), actualiza el histórico respetando la compactación >30 días y calcula las señales del Radar en `public/data/market.json`.
- `src/` + `scripts/build.mjs`: SPA en React + TypeScript empaquetada a estático con `esbuild-wasm` (compatible con Windows y Linux sin binarios nativos bloqueados) y enrutado por hash (`#/`, `#/radar`, `#/item/<categoria>/<id>`).

## Desarrollo local

1. Crea un archivo `.env` en la raíz con tu clave de la API comunitaria:
   ```env
   SFL_API_KEY=tu_api_key_aqui
   ```
2. Sincroniza bufos y recolecta datos:
   ```bash
   pip install -r requirements.txt
   python scripts/sync_buffs.py
   python scripts/fetch_market.py
   ```
3. Compila y sirve la web estática en local:
   ```bash
   npm install
   npm run build
   npm run serve
   ```
