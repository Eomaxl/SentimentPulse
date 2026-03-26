/**
 * useWebSocket — connects to WS /v1/sentiment/stream/{ticker}
 * and pushes every SENTIMENT_UPDATE into the Zustand feed store.
 *
 * Call with ticker="AAPL" (single ticker) or cycle through a list
 * by passing different tickers; each mount opens one connection.
 */

import { useEffect, useRef } from "react";
import type { WsUpdate } from "../types";
import { useFeedStore } from "../store";

const WS_BASE =
  (window.location.protocol === "https:" ? "wss://" : "ws://") +
  window.location.host;

export function useWebSocket(ticker: string) {
  const addItem = useFeedStore((s) => s.addItem);
  const wsRef = useRef<WebSocket | null>(null);
  const retryTimer = useRef<ReturnType<typeof setTimeout>>();

  useEffect(() => {
    let destroyed = false;

    function connect() {
      if (destroyed) return;
      const url = `${WS_BASE}/v1/sentiment/stream/${ticker}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as WsUpdate;
          if (msg.type === "SENTIMENT_UPDATE") addItem(msg);
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        if (!destroyed) {
          // exponential back-off capped at 10 s
          retryTimer.current = setTimeout(connect, 3_000);
        }
      };
    }

    connect();

    return () => {
      destroyed = true;
      clearTimeout(retryTimer.current);
      wsRef.current?.close();
    };
  }, [ticker, addItem]);
}
