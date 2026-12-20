// Public live map (also used as the base of the admin view).
import { useEffect, useState } from "react";
import { api, ServerInfo, TrackerEvent } from "./api";
import EventList from "./components/EventList";
import { EmergencyNotice } from "./components/Legal";
import LiveMap from "./components/LiveMap";
import Timeline from "./components/Timeline";
import { useLive } from "./useLive";

const FALLBACK_CENTER: [number, number] = [20, 0];

export function useNow(live: boolean) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(t);
  }, [live]);
  return now;
}

export function initialCenter(info: ServerInfo | null, events: TrackerEvent[]): [number, number] {
  if (info?.demo_center) return info.demo_center;
  const last = events[events.length - 1];
  if (last) return [last.lat, last.lon];
  return FALLBACK_CENTER;
}

export default function MapPage({ info }: { info: ServerInfo | null }) {
  const { events, nodes, connected } = useLive(false);
  const [live, setLive] = useState(true);
  const [replay, setReplay] = useState(Date.now() / 1000);
  const now = useNow(live);
  const cursor = live ? now : replay;
  const [center, setCenter] = useState<[number, number] | null>(null);
  const [panelOpen, setPanelOpen] = useState(window.innerWidth > 768);

  // Centre once: demo centre, else the newest event, else the nodes.
  useEffect(() => {
    if (center) return;
    if (info?.demo_center || events.length) setCenter(initialCenter(info, events));
    else if (nodes.length) setCenter([nodes[0].lat, nodes[0].lon]);
  }, [info, events, nodes, center]);

  return (
    <div className="h-screen w-screen flex flex-col">
      <header className="flex items-center justify-between px-4 py-2 bg-slate-900 border-b border-slate-800 z-[1000]">
        <div className="flex items-center gap-2">
          <img src="/icon.svg" className="w-7 h-7" alt="" />
          <h1 className="font-semibold">{info?.server_name ?? "Triangulation Watch"}</h1>
          <span className={`text-xs ${connected ? "text-green-400" : "text-slate-500"}`}>{connected ? "● live" : "○ reconnecting"}</span>
        </div>
        <div className="flex items-center gap-3 text-sm">
          <button className="md:hidden text-slate-300" onClick={() => setPanelOpen(!panelOpen)}>Events</button>
          <a href="/admin" className="text-slate-400 hover:text-white">Admin</a>
        </div>
      </header>
      <div className="flex-1 flex relative min-h-0">
        <div className="flex-1 relative">
          <LiveMap events={events} nodes={nodes} cursor={cursor} center={center ?? FALLBACK_CENTER} />
          <div className="absolute bottom-4 left-4 right-4 z-[1000] space-y-2">
            <Timeline cursor={cursor} live={live} historySeconds={info?.history_seconds ?? 3600}
              onChange={(t, l) => { setReplay(t); setLive(l); }} />
            <EmergencyNotice />
          </div>
        </div>
        {panelOpen && (
          <aside className="w-72 bg-slate-900 border-l border-slate-800 overflow-y-auto absolute md:static right-0 top-0 bottom-0 z-[1001]">
            <h2 className="px-3 py-2 text-xs uppercase tracking-wider text-slate-400">Recent events</h2>
            <EventList events={events} cursor={cursor} onSelect={(e) => setCenter([e.lat, e.lon])} />
          </aside>
        )}
      </div>
    </div>
  );
}

export async function loadInfo(): Promise<ServerInfo> {
  return api<ServerInfo>("/api/public/info");
}
