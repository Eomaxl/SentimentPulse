/**
 * SectorHeatmap — grid of all tracked tickers, colour-coded by avgSentiment.
 * Colour interpolation: red (#ef4444) at -1.0, gray (#6b7280) at 0, green (#22c55e) at +1.0.
 * Tooltip on hover shows ticker, company, avgSentiment, articleCount.
 *
 * Fetches each known sector in parallel, merges into a flat list.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import type { SectorTicker } from "../types";

// The 11 GICS sectors covered by our sp500_tickers.csv
const SECTORS = [
  "Technology",
  "Healthcare",
  "Financials",
  "Consumer Discretionary",
  "Consumer Staples",
  "Energy",
  "Industrials",
  "Communication Services",
  "Materials",
  "Utilities",
  "Real Estate",
];

/** Linear interpolation between two hex colours at t ∈ [0,1]. */
function lerpColor(a: [number, number, number], b: [number, number, number], t: number): string {
  const r = Math.round(a[0] + (b[0] - a[0]) * t);
  const g = Math.round(a[1] + (b[1] - a[1]) * t);
  const bl = Math.round(a[2] + (b[2] - a[2]) * t);
  return `rgb(${r},${g},${bl})`;
}

const RED:  [number, number, number] = [239, 68,  68];
const GRAY: [number, number, number] = [75,  85,  99];
const GRN:  [number, number, number] = [34, 197,  94];

function sentimentToColor(score: number): string {
  if (score >= 0) return lerpColor(GRAY, GRN, Math.min(score, 1));
  return lerpColor(RED, GRAY, Math.min(score + 1, 1));
}

function textColor(score: number): string {
  return Math.abs(score) > 0.3 ? "#fff" : "#d1d5db";
}

interface CellProps {
  item: SectorTicker;
}

function Cell({ item }: CellProps) {
  const [hovered, setHovered] = useState(false);
  const bg = sentimentToColor(item.avgSentiment);
  const score = item.avgSentiment;

  return (
    <div
      className="relative rounded-lg flex flex-col items-center justify-center cursor-default transition-transform hover:scale-105 hover:z-10 p-1"
      style={{ backgroundColor: bg, minHeight: 56 }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <span className="text-xs font-bold" style={{ color: textColor(score) }}>
        {item.ticker}
      </span>
      <span className="text-[10px] mt-0.5" style={{ color: textColor(score), opacity: 0.8 }}>
        {score >= 0 ? "+" : ""}{score.toFixed(2)}
      </span>

      {hovered && (
        <div className="absolute bottom-full mb-2 left-1/2 -translate-x-1/2 z-20 bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-xs shadow-xl whitespace-nowrap pointer-events-none">
          <p className="font-semibold text-gray-200">{item.ticker}</p>
          {item.company && <p className="text-gray-400">{item.company}</p>}
          <p className="text-gray-400">{item.sector}</p>
          <p className="mt-1">
            Sentiment:{" "}
            <span style={{ color: bg }}>
              {score >= 0 ? "+" : ""}{score.toFixed(4)}
            </span>
          </p>
          <p className="text-gray-500">{item.articleCount} articles (24h)</p>
        </div>
      )}
    </div>
  );
}

export function SectorHeatmap() {
  // Fetch all sectors in parallel and merge
  const queries = SECTORS.map((sector) =>
    // eslint-disable-next-line react-hooks/rules-of-hooks
    useQuery<SectorTicker[]>({
      queryKey: ["sector", sector],
      queryFn: () => api.sector(sector),
      refetchInterval: 120_000,
      staleTime: 60_000,
      retry: false,
    })
  );

  const isLoading = queries.some((q) => q.isLoading);
  const allData: SectorTicker[] = queries.flatMap((q) => q.data ?? []);

  // Deduplicate by ticker (same ticker may appear in multiple sector results)
  const byTicker = new Map<string, SectorTicker>();
  for (const item of allData) byTicker.set(item.ticker, item);
  const items = Array.from(byTicker.values()).sort((a, b) =>
    b.avgSentiment - a.avgSentiment
  );

  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4 flex flex-col h-full">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-300 uppercase tracking-wider">
          Sector Heatmap
        </h2>
        <div className="flex items-center gap-2 text-[10px] text-gray-500">
          <span className="w-3 h-3 rounded bg-red-500 inline-block" /> Negative
          <span className="w-3 h-3 rounded bg-gray-600 inline-block ml-2" /> Neutral
          <span className="w-3 h-3 rounded bg-green-500 inline-block ml-2" /> Positive
        </div>
      </div>

      {isLoading && items.length === 0 && (
        <div className="flex-1 flex items-center justify-center text-gray-600 text-sm">
          Loading…
        </div>
      )}

      {!isLoading && items.length === 0 && (
        <div className="flex-1 flex items-center justify-center text-gray-600 text-sm">
          No sector data — pipeline warming up
        </div>
      )}

      {items.length > 0 && (
        <div className="grid gap-1.5 flex-1" style={{
          gridTemplateColumns: "repeat(auto-fill, minmax(60px, 1fr))",
        }}>
          {items.map((item) => (
            <Cell key={item.ticker} item={item} />
          ))}
        </div>
      )}
    </div>
  );
}
