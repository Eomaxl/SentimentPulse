/**
 * SentimentTickerTape — horizontal scrolling marquee of the latest classified
 * headlines, colour-coded green (positive) / red (negative) / gray (neutral).
 *
 * Reads from the Zustand feed store populated by useMultiTickerWs.
 */

import { useFeedStore } from "../store";
import type { WsUpdate } from "../types";
import clsx from "clsx";

const BADGE: Record<WsUpdate["sentiment"], string> = {
  positive: "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40",
  negative: "bg-red-500/20 text-red-300 border border-red-500/40",
  neutral:  "bg-gray-600/30 text-gray-400 border border-gray-600/40",
};

const DOT: Record<WsUpdate["sentiment"], string> = {
  positive: "bg-emerald-400",
  negative: "bg-red-400",
  neutral:  "bg-gray-500",
};

function TapeItem({ item }: { item: WsUpdate }) {
  return (
    <span className="inline-flex items-center gap-2 px-4 py-1 shrink-0">
      <span className={clsx("inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-xs font-semibold uppercase tracking-wide", BADGE[item.sentiment])}>
        <span className={clsx("w-1.5 h-1.5 rounded-full", DOT[item.sentiment])} />
        {item.ticker}
      </span>
      <span className="text-sm text-gray-300 max-w-md truncate">
        {item.headline}
      </span>
      <span className="text-xs text-gray-600 ml-1 shrink-0">
        {item.source}
      </span>
      <span className="text-gray-700 mx-2 shrink-0">·</span>
    </span>
  );
}

export function SentimentTickerTape() {
  const items = useFeedStore((s) => s.items);

  if (items.length === 0) {
    return (
      <div className="flex items-center justify-center h-10 text-gray-600 text-sm">
        Awaiting live headlines…
      </div>
    );
  }

  // Duplicate the list so the CSS marquee loops seamlessly
  const doubled = [...items, ...items];

  return (
    <div className="overflow-hidden w-full">
      <div className="flex animate-ticker-scroll whitespace-nowrap">
        {doubled.map((item, idx) => (
          <TapeItem key={`${item.ticker}-${item.publishedAt}-${idx}`} item={item} />
        ))}
      </div>
    </div>
  );
}
