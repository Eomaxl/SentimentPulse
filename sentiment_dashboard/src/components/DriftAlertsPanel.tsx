/**
 * DriftAlertsPanel — polls GET /v1/sentiment/drift-alerts every 60 s.
 * Shows tickers whose |zScore| >= 2.0 with direction, z-score, and a
 * 6-hour sparkline fetched from /history.
 */

import { useQuery } from "@tanstack/react-query";
import { LineChart, Line, ResponsiveContainer } from "recharts";
import { api } from "../api";
import type { DriftAlert, HistoryPoint } from "../types";

function directionLabel(d: DriftAlert["direction"]): string {
  return d === "positive_surge" ? "Positive Surge" : "Negative Crash";
}

function directionIcon(d: DriftAlert["direction"]): string {
  return d === "positive_surge" ? "↑" : "↓";
}

function directionClass(d: DriftAlert["direction"]): string {
  return d === "positive_surge"
    ? "text-emerald-400 bg-emerald-500/10 border-emerald-500/30"
    : "text-red-400 bg-red-500/10 border-red-500/30";
}

function Sparkline({ ticker }: { ticker: string }) {
  const { data = [] } = useQuery<HistoryPoint[]>({
    queryKey: ["sparkline", ticker],
    queryFn: () => api.history(ticker, "6h"),
    staleTime: 60_000,
    retry: false,
  });

  if (data.length === 0) return <div className="w-20 h-8 bg-gray-800 rounded" />;

  const chartData = data.map((p) => ({ v: p.avgSentiment }));

  return (
    <div className="w-20 h-8">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={chartData}>
          <Line
            type="monotone"
            dataKey="v"
            stroke="#60a5fa"
            strokeWidth={1.5}
            dot={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function AlertRow({ alert }: { alert: DriftAlert }) {
  const dc = directionClass(alert.direction);
  return (
    <div className={`flex items-center gap-3 px-3 py-2.5 rounded-lg border ${dc} bg-opacity-10`}>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-bold text-sm">{alert.ticker}</span>
          <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${dc} border`}>
            {directionIcon(alert.direction)} {directionLabel(alert.direction)}
          </span>
        </div>
        <div className="flex items-center gap-3 mt-0.5 text-xs text-gray-500">
          <span>z = {alert.zScore >= 0 ? "+" : ""}{alert.zScore.toFixed(2)}σ</span>
          <span>score {alert.currentSentiment >= 0 ? "+" : ""}{alert.currentSentiment.toFixed(3)}</span>
          <span>window {alert.windowSize}pts</span>
        </div>
      </div>
      <Sparkline ticker={alert.ticker} />
    </div>
  );
}

export function DriftAlertsPanel() {
  const { data: alerts = [], isLoading, dataUpdatedAt } = useQuery<DriftAlert[]>({
    queryKey: ["drift-alerts"],
    queryFn: () => api.driftAlerts(),
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: false,
  });

  const updatedAt = dataUpdatedAt
    ? new Date(dataUpdatedAt).toLocaleTimeString()
    : null;

  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4 flex flex-col h-full">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-300 uppercase tracking-wider">
          Drift Alerts
          {alerts.length > 0 && (
            <span className="ml-2 text-xs font-normal px-1.5 py-0.5 rounded-full bg-red-500/20 text-red-400 border border-red-500/30">
              {alerts.length}
            </span>
          )}
        </h2>
        <span className="text-[10px] text-gray-600">
          |z| ≥ 2.0σ · refresh 60s{updatedAt ? ` · ${updatedAt}` : ""}
        </span>
      </div>

      {isLoading && (
        <div className="flex-1 flex items-center justify-center text-gray-600 text-sm">
          Loading…
        </div>
      )}

      {!isLoading && alerts.length === 0 && (
        <div className="flex-1 flex items-center justify-center flex-col gap-2">
          <span className="text-2xl">✓</span>
          <span className="text-gray-600 text-sm">No drift alerts — all tickers within ±2σ</span>
        </div>
      )}

      {alerts.length > 0 && (
        <div className="flex flex-col gap-2 overflow-y-auto flex-1">
          {alerts
            .sort((a, b) => Math.abs(b.zScore) - Math.abs(a.zScore))
            .map((alert) => (
              <AlertRow key={alert.ticker} alert={alert} />
            ))}
        </div>
      )}
    </div>
  );
}
