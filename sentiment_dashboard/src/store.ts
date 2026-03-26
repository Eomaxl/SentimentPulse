/**
 * Zustand store for real-time WebSocket state.
 * The ticker tape and latest sentiment cards read from here.
 */

import { create } from "zustand";
import type { WsUpdate } from "./types";

const MAX_FEED = 80;   // keep last 80 headlines in the tape

interface FeedState {
  items: WsUpdate[];
  addItem: (item: WsUpdate) => void;
  clear: () => void;
}

export const useFeedStore = create<FeedState>((set) => ({
  items: [],
  addItem: (item) =>
    set((s) => ({
      items: [item, ...s.items].slice(0, MAX_FEED),
    })),
  clear: () => set({ items: [] }),
}));
