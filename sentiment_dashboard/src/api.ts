/**
 * Thin fetch wrappers for all SentimentPulse API endpoints.
 * Base URL defaults to same-origin (Vite proxy handles /v1 → localhost:8081).
 */

import type {
  DriftAlert,
  HealthStatus,
  HistoryPoint,
  LatestSentiment,
  SectorTicker,
} from "./types";

const BASE = "";   // Vite proxies /v1 → http://localhost:8081

async function get<T>(path: string): Promise<T> {
  const resp = await fetch(`${BASE}${path}`);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw Object.assign(new Error(body?.detail?.message ?? resp.statusText), {
      status: resp.status,
      body,
    });
  }
  return resp.json();
}

export const api = {
  /** Latest Redis snapshot for a single ticker. */
  latest(ticker: string): Promise<LatestSentiment> {
    return get(`/v1/sentiment/${ticker.toUpperCase()}/latest`);
  },

  /** Time-series history (continuous aggregate). */
  history(
    ticker: string,
    resolution: "1h" | "6h" | "1d" = "1h"
  ): Promise<HistoryPoint[]> {
    return get(`/v1/sentiment/${ticker.toUpperCase()}/history?resolution=${resolution}`);
  },

  /** All tickers in a sector, sorted by avgSentiment desc. */
  sector(sector: string): Promise<SectorTicker[]> {
    return get(`/v1/sentiment/sector/${encodeURIComponent(sector)}`);
  },

  /** All sectors — fetches each unique sector from the sp500 list. */
  allSectors(): Promise<SectorTicker[]> {
    return get("/v1/sentiment/sector/all");
  },

  /** Tickers whose |zScore| >= threshold. */
  driftAlerts(threshold = 2.0): Promise<DriftAlert[]> {
    return get(`/v1/sentiment/drift-alerts?threshold=${threshold}`);
  },

  /** Health of DB + Redis. */
  health(): Promise<HealthStatus> {
    return get("/v1/sentiment/health");
  },
};
