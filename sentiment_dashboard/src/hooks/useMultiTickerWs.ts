/**
 * Cycles through a list of tickers, opening one WebSocket per ticker.
 * Limits to MAX_CONNECTIONS simultaneous sockets to stay within browser limits.
 */

import { useEffect, useRef } from "react";
import type { WsUpdate } from "../types";
import { useFeedStore } from "../store";

const WS_BASE =
  (window.location.protocol === "https:" ? "wss://" : "ws://") +
  window.location.host;

const MAX_CONNECTIONS = 10;

export function useMultiTickerWs(tickers: string[]) {
  const addItem = useFeedStore((s) => s.addItem);
  const socketsRef = useRef<WebSocket[]>([]);

  useEffect(() => {
    const subset = tickers.slice(0, MAX_CONNECTIONS);
    const sockets: WebSocket[] = [];

    for (const ticker of subset) {
      const ws = new WebSocket(`${WS_BASE}/v1/sentiment/stream/${ticker}`);
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as WsUpdate;
          if (msg.type === "SENTIMENT_UPDATE") addItem(msg);
        } catch {
          // ignore
        }
      };
      sockets.push(ws);
    }

    socketsRef.current = sockets;
    return () => sockets.forEach((ws) => ws.close());
  }, [tickers.join(","), addItem]);  // eslint-disable-line react-hooks/exhaustive-deps
}
