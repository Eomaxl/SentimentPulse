/**
 * PerTickerChart — 24-hour sentiment line chart for a selected ticker.
 * Uses recharts LineChart with reference lines at 0, +0.5, -0.5.
 * Allows switching between AAPL / MSFT / NVDA via tab buttons.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ResponsiveContainer,
  Legend,
} from "recharts";
import { api } from "../api";
import type { HistoryPoint } from "../types";

const FEATURED = ["AAPL", "MSFT", "NVDA"] as const;

function fmt(iso: string) {
  const d = new Date(iso);
  return `${d.getUTCHours().toString().padStart(2, "0")}:${d.getUTCMinutes().toString().padStart(2, "0")}`;
}

function scoreColor(score: number): string {
  if (score >= 0.15) return "#34d399";  // emerald
  if (score <= -0.15) return "#f87171"; // red
  return "#9ca3af";                      // gray
}

// Custom tooltip
function CustomTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value: number; name: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  const val = payload[0]?.value ?? 0;
  return (
    <div className="bg-gray-900 border border-gray-700 rounded px-3 py-2 text-xs">
      <p className="text-gray-400 mb-1">{label} UTC</p>
      <p style={{ color: scoreColor(val) }}>
        Sentiment: {val >= 0 ? "+" : ""}{val.toFixed(3)}
      </p>
      {payload[1] && (
        <p className="text-gray-400">Articles: {payload[1].value}</p>
      )}
    </div>
  );
}

export function PerTickerChart() {
  const [ticker, setTicker] = useState<string>("AAPL");

  const { data = [], isLoading, isError } = useQuery<HistoryPoint[]>({
    queryKey: ["history", ticker],
    queryFn: () => api.history(ticker, "1h"),
    refetchInterval: 60_000,
    staleTime: 30_000,
  });

  const chartData = data.map((p) => ({
    time: fmt(p.bucket),
    sentiment: parseFloat(p.avgSentiment.toFixed(4)),
    articles: p.articleCount,
  }));

  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4 h-full flex flex-col">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-300 uppercase tracking-wider">
          24h Sentiment — {ticker}
        </h2>
        <div className="flex gap-1">
          {FEATURED.map((t) => (
            <button
              key={t}
              onClick={() => setTicker(t)}
              className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                ticker === t
                  ? "bg-blue-600 text-white"
                  : "bg-gray-800 text-gray-400 hover:text-gray-200"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      {isLoading && (
        <div className="flex-1 flex items-center justify-center text-gray-600 text-sm">
          Loading…
        </div>
      )}
      {isError && (
        <div className="flex-1 flex items-center justify-center text-red-500 text-sm">
          API unavailable — start the backend
        </div>
      )}
      {!isLoading && !isError && chartData.length === 0 && (
        <div className="flex-1 flex items-center justify-center text-gray-600 text-sm">
          No data yet — pipeline is warming up
        </div>
      )}
      {!isLoading && !isError && chartData.length > 0 && (
        <div className="flex-1">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 4, right: 8, bottom: 0, left: -16 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
              <XAxis
                dataKey="time"
                tick={{ fill: "#6b7280", fontSize: 11 }}
                tickLine={false}
                axisLine={{ stroke: "#374151" }}
                interval="preserveStartEnd"
              />
              <YAxis
                domain={[-1, 1]}
                tick={{ fill: "#6b7280", fontSize: 11 }}
                tickLine={false}
                axisLine={false}
                tickCount={5}
              />
              <Tooltip content={<CustomTooltip />} />
              <Legend
                wrapperStyle={{ fontSize: 11, color: "#6b7280" }}
                iconType="circle"
                iconSize={8}
              />
              <ReferenceLine y={0} stroke="#374151" strokeDasharray="4 2" />
              <ReferenceLine y={0.5}  stroke="#065f46" strokeDasharray="2 4" strokeOpacity={0.6} />
              <ReferenceLine y={-0.5} stroke="#7f1d1d" strokeDasharray="2 4" strokeOpacity={0.6} />
              <Line
                type="monotone"
                dataKey="sentiment"
                name="Avg Sentiment"
                stroke="#60a5fa"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, fill: "#60a5fa" }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
