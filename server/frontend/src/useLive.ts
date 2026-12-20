// Live data hook: loads the last hour of events, then follows the WebSocket.
//
// The socket reconnects with backoff, so a server restart (e.g. an automatic
// update) heals itself without a page reload.
import { useEffect, useRef, useState } from "react";
import { api, liveSocketUrl, PublicNode, TrackerEvent } from "./api";

export interface SimTruth {
  kind: "siren" | "impulse";
  event_type: string;
  lat: number;
  lon: number;
  t: number;
}

export function useLive(admin: boolean) {
  const [events, setEvents] = useState<TrackerEvent[]>([]);
  const [nodes, setNodes] = useState<PublicNode[]>([]);
  const [truth, setTruth] = useState<SimTruth[]>([]);
  const [connected, setConnected] = useState(false);
  const retry = useRef(1000);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let timer: number | undefined;

    const loadHistory = () =>
      api<TrackerEvent[]>(admin ? "/api/admin/events" : "/api/public/events")
        .then(setEvents)
        .catch(() => {});
    const loadNodes = () =>
      api<PublicNode[]>("/api/public/nodes")
        .then(setNodes)
        .catch(() => {});

    const connect = () => {
      ws = new WebSocket(liveSocketUrl());
      ws.onopen = () => {
        setConnected(true);
        retry.current = 1000;
        loadHistory();
      };
      ws.onmessage = (m) => {
        const msg = JSON.parse(m.data);
        if (msg.type === "event") {
          setEvents((prev) => {
            const cutoff = Date.now() / 1000 - 3600;
            return [...prev.filter((e) => e.created > cutoff), msg.event];
          });
        } else if (msg.type === "sim_truth") {
          setTruth((prev) => [...prev.slice(-400), msg.truth]);
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (closed) return;
        timer = window.setTimeout(connect, retry.current);
        retry.current = Math.min(retry.current * 2, 30000);
      };
    };

    loadNodes();
    const nodeTimer = window.setInterval(loadNodes, 15000);
    connect();
    return () => {
      closed = true;
      window.clearTimeout(timer);
      window.clearInterval(nodeTimer);
      ws?.close();
    };
  }, [admin]);

  return { events, nodes, truth, connected, clearTruth: () => setTruth([]) };
}
