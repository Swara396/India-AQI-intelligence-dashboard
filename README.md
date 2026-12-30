# India AQI Intelligence Dashboard — XKDR / CPCB data

A local dashboard for recorded pollutant observations from the XKDR India Air Quality Database. The Python backend keeps the API key out of browser code.

## What it provides
- Search across the XKDR CPCB station catalogue by Indian city, state or station name.
- National view, city view, individual station view and nearest-station selection using browser location.
- Latest available daily pollutant observations and source timestamps.
- Historical pollutant charts for the last 24 hours (hourly), 7 days (daily), and 12 months (monthly).
- Charts display the API-provided period minimum, mean and maximum. Missing periods remain missing; values are not interpolated.
- Station map, station table, and clearly labelled indicative AQI estimate.

## Important data limitation
XKDR publishes pollutant concentrations, not an official CPCB composite AQI time series or a guaranteed real-time feed. The dashboard's AQI figure is an indicative CPCB-breakpoint estimate from available same-date daily pollutant averages; it is not an official CPCB-issued AQI. The dashboard labels freshness from the actual observation timestamp and does not fabricate or forward-fill readings. If the newest XKDR record is old, the interface reports stale data rather than claiming real-time status.

## Setup (Windows)
1. Extract this ZIP.
2. Copy `.env.example` and rename the copy to `.env`.
3. Open `.env` and set `AQI_API_KEY=your_actual_key`.
4. Double-click `run_dashboard.bat`.
5. Open http://localhost:8000 and keep the terminal open.

Python 3.9+ is required. No pip packages are needed.

## API routes
- `/api/status` — XKDR metadata and key validation.
- `/api/locations?q=Mumbai` — searchable city/station catalogue.
- `/api/stations` — CPCB station metadata and coordinates.
- `/api/live?city=Mumbai` — latest available daily pollutant aggregates.
- `/api/history?city=Mumbai&parameter=PM2.5&start=2026-12-22&end=2026-12-29&agg=daily` — raw aggregated records including min, mean, max and sample count.

## Troubleshooting
- If a browser tab shows 404 on `/api/...`, start `run_dashboard.bat`; do not use `python -m http.server`.
- If the key is missing or rejected, check `.env` is in the same folder as `server.py`, is named exactly `.env` (not `.env.txt`), and restart the server.
- If readings are stale, that is a source-data freshness issue, not a display issue. Check `/api/status` for the database's export date and compare it with station observation timestamps.
- The map and charts use external CDN resources, so internet access is required.

## Attribution
Credit: **India Air Quality Database, XKDR Forum**, using observations from the **CPCB Continuous Ambient Air Quality Monitoring (CAAQM) network**. The dataset is published under CC BY 4.0. Values are published as received from source networks without gap filling or outlier removal and are not validated for regulatory or medical decisions.

API documentation: https://airquality.xkdr.org/v1/docs
Public API reference: https://github.com/xKDR/Air-Quality-Database/blob/main/docs/PUBLIC_API.md
