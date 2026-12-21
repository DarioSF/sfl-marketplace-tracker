# Sunflower Land Marketplace Tracker

Réplica estática y 100% gratuita del Marketplace de **Sunflower Land** con historial de precios interactivo por ítem, desplegada en GitHub Pages y actualizada automáticamente cada hora mediante GitHub Actions.

## Características

- **Snapshot completo del mercado**: más de 3.300 ítems entre *Resources*, *Collectibles*, *Wearables*, *Buds*, *Pets* y *Economies*.
- **Gráficas interactivas por ítem**: impulsadas por TradingView Lightweight Charts, con carga bajo demanda desde `data/history/<categoria>/<id>.json`, selector temporal (`24h`, `7d`, `30d`, `Todo`) y conversión en vivo `FLOWER` ↔ `USD`.
- **Métricas reales 24h**: floor actual, mejor oferta, última venta, spread, número de listados/ofertas, volumen 24h y variación porcentual 24h.
- **Actualización automática**: workflow horario en GitHub Actions que respeta el límite oficial de peticiones y vuelve a desplegar GitHub Pages automáticamente cuando hay cambios.

## Arquitectura

- **Recolector (`scripts/fetch_market.py`)**: consulta `GET https://api.sunflower-land.com/community/data?type=marketplaceActivity` usando la cabecera `x-api-key` (almacenada de forma segura en GitHub Actions Secrets como `SFL_API_KEY`), resuelve nombres y sprites oficiales y mantiene hasta 90 días de histórico compacto por ítem.
- **Frontend (`src/`)**: SPA estática en React + TypeScript + Vite (`base: './'`) con enrutado por hash (`#/item/<categoria>/<id>`) totalmente compatible con GitHub Pages.

## Desarrollo local

1. Crea un archivo `.env` en la raíz con tu clave de la API comunitaria:
   ```env
   SFL_API_KEY=tu_api_key_aqui
   ```
2. Recolecta un snapshot local:
   ```bash
   pip install -r requirements.txt
   python scripts/fetch_market.py
   ```
3. Compila y sirve la interfaz web en local:
   ```bash
   npm install
   npm run build
   npm run serve
   ```
