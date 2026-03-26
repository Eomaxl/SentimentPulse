/**
 * SentimentPulse Dashboard — root layout.
 *
 * Layout:
 *   ┌─────────────────────────────────────────────┐
 *   │  Header + live status bar                   │
 *   ├─────────────────────────────────────────────┤
 *   │  Ticker Tape (full width)                   │
 *   ├──────────────────────┬──────────────────────┤
 *   │  Per-Ticker Chart    │  Drift Alerts Panel  │
 *   ├──────────────────────┴──────────────────────┤
 *   │  Sector Heatmap (full width)                │
 *   └─────────────────────────────────────────────┘
 *   Pipeline Health (bottom bar)
 */

import { useMultiTickerWs } from "./hooks/useMultiTickerWs";
import { SentimentTickerTape } from "./components/SentimentTickerTape";
import { PerTickerChart } from "./components/PerTickerChart";
import { SectorHeatmap } from "./components/SectorHeatmap";
import { DriftAlertsPanel } from "./components/DriftAlertsPanel";
import { PipelineHealth } from "./components/PipelineHealth";

// Subscribe to the 10 highest-volume tickers for the live tape
const WATCHED_TICKERS = [
  "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN",
  "META", "TSLA", "JPM", "V", "UNH",
];

export function App() {
  useMultiTickerWs(WATCHED_TICKERS);

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100 flex flex-col">
      {/* Header */}
      <header className="border-b border-gray-800 px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-lg font-bold tracking-tight text-white">
            Sentiment<span className="text-blue-400">Pulse</span>
          </span>
          <span className="text-xs text-gray-600 border border-gray-800 rounded px-2 py-0.5">
            Financial NLP · FinBERT · Real-time
          </span>
        </div>
        <div className="flex items-center gap-4 text-xs text-gray-500">
          <span>Bloomberg BQuant Textual Analytics · open-source replica</span>
          <span className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            LIVE
          </span>
        </div>
      </header>

      {/* Ticker Tape */}
      <div className="ticker-tape-wrapper border-b border-gray-800 bg-gray-900/50 py-2 px-4 overflow-hidden">
        <SentimentTickerTape />
      </div>

      {/* Main grid */}
      <main className="flex-1 p-4 grid gap-4" style={{
        gridTemplateRows: "minmax(280px, 1fr) minmax(240px, 1fr) auto",
      }}>
        {/* Row 1: Chart + Alerts */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <div className="lg:col-span-3">
            <PerTickerChart />
          </div>
          <div className="lg:col-span-2">
            <DriftAlertsPanel />
          </div>
        </div>

        {/* Row 2: Heatmap */}
        <SectorHeatmap />

        {/* Row 3: Health bar */}
        <PipelineHealth />
      </main>
    </div>
  );
}
