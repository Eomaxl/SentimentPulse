/**
 * PipelineHealth — shows API /health status: DB, Redis, model version,
 * and the last-updated timestamp from the live feed.
 */

import { useQuery } from "@tanstack/react-query";
import { useFeedStore } from "../store";
import { api } from "../api";
import type { HealthStatus } from "../types";

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span
      className={`inline-block w-2 h-2 rounded-full ${ok ? "bg-emerald-400" : "bg-red-400"} mr-1.5`}
    />
  );
}

function ComponentRow({ label, value }: { label: string; value: string }) {
  const ok = value === "ok";
  return (
    <div className="flex items-center justify-between text-xs py-1 border-b border-gray-800 last:border-0">
      <span className="text-gray-500">{label}</span>
      <span className={`flex items-center font-medium ${ok ? "text-emerald-400" : "text-red-400"}`}>
        <StatusDot ok={ok} />
        {value}
      </span>
    </div>
  );
}

export function PipelineHealth() {
  const items = useFeedStore((s) => s.items);
  const lastItem = items[0];

  const { data, isError } = useQuery<HealthStatus>({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 30_000,
    staleTime: 15_000,
    retry: false,
  });

  const status = isError ? "error" : (data?.status ?? "loading");
  const statusColor =
    status === "ok"
      ? "text-emerald-400"
      : status === "degraded" || status === "error"
      ? "text-red-400"
      : "text-gray-500";

  return (
    <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-gray-300 uppercase tracking-wider">
          Pipeline Health
        </h2>
        <span className={`text-xs font-bold uppercase ${statusColor}`}>{status}</span>
      </div>

      <div className="space-y-0">
        <ComponentRow
          label="TimescaleDB"
          value={data?.components.timescaledb ?? "—"}
        />
        <ComponentRow
          label="Redis"
          value={data?.components.redis ?? "—"}
        />
      </div>

      <div className="mt-3 pt-3 border-t border-gray-800 text-xs text-gray-500 space-y-1">
        <div className="flex justify-between">
          <span>Feed items (session)</span>
          <span className="text-gray-300 font-medium">{items.length}</span>
        </div>
        {lastItem && (
          <div className="flex justify-between">
            <span>Last headline</span>
            <span className="text-gray-300 font-medium truncate max-w-[140px] text-right">
              {lastItem.ticker} · {new Date(lastItem.publishedAt).toLocaleTimeString()}
            </span>
          </div>
        )}
        {data?.version && (
          <div className="flex justify-between">
            <span>API version</span>
            <span className="text-gray-300 font-medium">{data.version}</span>
          </div>
        )}
      </div>
    </div>
  );
}
