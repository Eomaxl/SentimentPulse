// ── API response shapes ────────────────────────────────────────────────────────

export interface LatestSentiment {
  ticker: string;
  sentiment: "positive" | "negative" | "neutral";
  sentimentScore: number;       // [-1, +1]
  probPositive: number;
  probNegative: number;
  probNeutral: number;
  headline: string;
  publishedAt: string;          // ISO-8601
  modelVersion: string;
  company?: string;
  sector?: string;
}

export interface HistoryPoint {
  bucket: string;               // ISO-8601
  ticker: string;
  avgSentiment: number;
  articleCount: number;
  positiveCount: number;
  negativeCount: number;
}

export interface SectorTicker {
  ticker: string;
  sector: string;
  avgSentiment: number;
  articleCount: number;
  company?: string;
}

export type DriftDirection = "positive_surge" | "negative_crash";

export interface DriftAlert {
  ticker: string;
  currentSentiment: number;
  zScore: number;
  direction: DriftDirection;
  windowSize: number;
}

export interface HealthStatus {
  status: "ok" | "degraded";
  components: {
    timescaledb: string;
    redis: string;
  };
  version?: string;
}

// ── WebSocket push message ─────────────────────────────────────────────────────

export interface WsUpdate {
  type: "SENTIMENT_UPDATE";
  ticker: string;
  sentiment: "positive" | "negative" | "neutral";
  sentimentScore: number;
  headline: string;
  source: string;
  publishedAt: string;
  scores?: {
    positive: number;
    negative: number;
    neutral: number;
  };
}
