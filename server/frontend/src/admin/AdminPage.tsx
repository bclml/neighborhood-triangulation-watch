// Admin area: first-run setup (with Terms acceptance), login, and tabs.
import { lazy, Suspense, useEffect, useState } from "react";
import { api, ServerInfo, session, TrackerEvent } from "../api";
import EventList from "../components/EventList";
import { TermsText } from "../components/Legal";
import LiveMap from "../components/LiveMap";
import Timeline from "../components/Timeline";
import { initialCenter, useNow } from "../MapPage";
import { useLive } from "../useLive";
import type { RelayLink } from "../components/LiveMap";
import { NodesPanel } from "./NodesPanel";
import { FederationPanel, PairingPanel, SettingsPanel, UpdateBanner } from "./Panels";
import SimulatorPanel from "./SimulatorPanel";
// Loaded on demand: esptool-js is large and only admins flashing nodes need it.
const FlasherPanel = lazy(() => import("./flasher/FlasherPanel"));

type Tab = "simulator" | "nodes" | "flash" | "federation" | "pairing" | "settings";
const TABS: Tab[] = ["simulator", "nodes", "flash", "federation", "pairing", "settings"];

// ?tab=flash (where /flash redirects) opens a tab directly.
function tabFromUrl(): Tab {
  const t = new URLSearchParams(location.search).get("tab") as Tab | null;
  return t && TABS.includes(t) ? t : "simulator";
}

export interface AdminNode {
  id: string;
  name: string;
  origin: string;
  lat: number | null;
  lon: number | null;
  fallback_lat: number | null;
  fallback_lon: number | null;
  gps_lock: number;
  pps_synced: number;
  simulated: number;
  firmware: string | null;
  online: boolean;
  last_seen: number | null;
  // Neighbour kits / owner
  ble_name: string | null;
  claimed: boolean;
  owner_label: string | null;
  owner_types: string[] | null;
  // Relay mesh
  uplink: "wifi" | "relay" | null;
  parent_node: string | null;
  hops: number | null;
  relay_children: number | null;
  relay_admin: number | null;
  relay_owner: number;
  relay_allowed: boolean;
  // VPN
  vpn_enabled: number | null;
  vpn_active: boolean;
  vpn_handshake_age_s: number | null;
}

export default function AdminPage({ info, refreshInfo }: { info: ServerInfo | null; refreshInfo: () => void }) {
  const [authed, setAuthed] = useState(!!session.token);
  if (!info) return <p className="p-6">Loading…</p>;
  if (info.needs_setup) return <Setup onDone={() => { setAuthed(true); refreshInfo(); }} />;
  if (!authed) return <Login onDone={() => setAuthed(true)} />;
  return <AdminConsole info={info} onLogout={() => setAuthed(false)} />;
}

function Setup({ onDone }: { onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [terms, setTerms] = useState("");
  const [accept, setAccept] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    api<string>("/api/public/terms").then(setTerms).catch(() => {});
  }, []);
  const submit = async () => {
    setErr("");
    if (pw.length < 10) return setErr("Use at least 10 characters.");
    if (pw !== pw2) return setErr("Passwords don't match.");
    try {
      const r = await api<{ token: string }>("/api/admin/setup", { method: "POST", body: { password: pw, accept_terms: accept } });
      session.set(r.token);
      onDone();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <div className="max-w-2xl mx-auto p-6 space-y-4">
      <h1 className="text-2xl font-bold">Set up this server</h1>
      <p className="text-slate-300 text-sm">
        Choose an admin password. Before running a sensor network you must read and accept the Terms of Use,
        which explain your legal responsibilities as the host.
      </p>
      <div className="h-72 overflow-y-auto bg-slate-900 border border-slate-700 rounded-lg p-4">
        <TermsText text={terms || "Loading Terms of Use…"} />
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} className="mt-1" />
        <span>I have read and accept the Terms of Use, and I am responsible for complying with the laws that apply where my server and sensors operate.</span>
      </label>
      <input className="input" type="password" placeholder="Admin password" value={pw} onChange={(e) => setPw(e.target.value)} />
      <input className="input" type="password" placeholder="Repeat password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
      {err && <p className="text-rose-400 text-sm">{err}</p>}
      <button className="btn" disabled={!accept} onClick={submit}>Create admin account</button>
    </div>
  );
}

function Login({ onDone }: { onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const submit = async () => {
    try {
      const r = await api<{ token: string }>("/api/admin/login", { method: "POST", body: { password: pw } });
      session.set(r.token);
      onDone();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <div className="max-w-sm mx-auto p-6 mt-20 space-y-3">
      <h1 className="text-xl font-bold">Admin login</h1>
      <input className="input" type="password" placeholder="Password" value={pw}
        onChange={(e) => setPw(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} />
      {err && <p className="text-rose-400 text-sm">{err}</p>}
      <button className="btn w-full" onClick={submit}>Log in</button>
      <a href="/" className="block text-center text-sm text-slate-400">← Back to map</a>
    </div>
  );
}

function AdminConsole({ info, onLogout }: { info: ServerInfo; onLogout: () => void }) {
  const { events, nodes, truth, connected, clearTruth } = useLive(true);
  const [adminNodes, setAdminNodes] = useState<AdminNode[]>([]);
  const [tab, setTab] = useState<Tab>(tabFromUrl());
  const [flashNode, setFlashNode] = useState<string | null>(null);
  const [live, setLive] = useState(true);
  const [replay, setReplay] = useState(Date.now() / 1000);
  const now = useNow(live);
  const cursor = live ? now : replay;
  const [center, setCenter] = useState<[number, number]>(initialCenter(info, events));
  const [viewCenter, setViewCenter] = useState<[number, number]>(center);
  const [picked, setPicked] = useState<[number, number] | null>(null);

  useEffect(() => setViewCenter(center), [center]);

  // Centre once data arrives (demo centre, newest event, or first node).
  const [centred, setCentred] = useState(!!info.demo_center);
  useEffect(() => {
    if (centred) return;
    const n = adminNodes.find((x) => x.lat != null);
    if (events.length) setCenter(initialCenter(info, events));
    else if (n) setCenter([n.lat!, n.lon!]);
    else return;
    setCentred(true);
  }, [events, adminNodes, centred, info]);

  const [relayLinks, setRelayLinks] = useState<RelayLink[]>([]);
  const loadNodes = () => {
    api<{ links: RelayLink[] }>("/api/admin/relay").then((r) => setRelayLinks(r.links)).catch(() => {});
    return loadNodesOnly();
  };
  const loadNodesOnly = () => api<AdminNode[]>("/api/admin/nodes").then(setAdminNodes).catch(() => {});
  useEffect(() => {
    loadNodes();
    const t = window.setInterval(loadNodes, 5000);
    return () => window.clearInterval(t);
  }, []);

  const logout = async () => {
    await api("/api/admin/logout", { method: "POST" }).catch(() => {});
    session.set(null);
    onLogout();
  };

  const tabs: [Tab, string][] = [
    ["simulator", "Simulator"], ["nodes", "Nodes"], ["flash", "Flash"], ["federation", "Federation"],
    ["pairing", "App pairing"], ["settings", "Settings"],
  ];

  return (
    <div className="h-screen w-screen flex flex-col">
      <header className="flex items-center justify-between px-4 py-2 bg-slate-900 border-b border-slate-800 z-[1000]">
        <div className="flex items-center gap-2">
          <img src="/icon.svg" className="w-7 h-7" alt="" />
          <h1 className="font-semibold">{info.server_name} · Admin</h1>
          <span className={`text-xs ${connected ? "text-green-400" : "text-slate-500"}`}>{connected ? "● live" : "○"}</span>
        </div>
        <div className="flex gap-4 text-sm">
          <a href="/" className="text-slate-400 hover:text-white">Public map</a>
          <button onClick={logout} className="text-slate-400 hover:text-white">Log out</button>
        </div>
      </header>
      <UpdateBanner />
      <div className="flex-1 flex min-h-0 flex-col md:flex-row">
        <div className="flex-1 relative min-h-[45vh]">
          <LiveMap events={events} nodes={nodes} adminNodes={adminNodes} truth={truth} cursor={cursor} center={center}
            relayLinks={relayLinks}
            showMethods onMapClick={(la, lo) => setPicked([la, lo])} onCenterChange={(la, lo) => setViewCenter([la, lo])} />
          <div className="absolute bottom-4 left-4 right-4 z-[1000]">
            <Timeline cursor={cursor} live={live} historySeconds={info.history_seconds}
              onChange={(t, l) => { setReplay(t); setLive(l); }} />
          </div>
          <div className="absolute top-3 right-3 z-[1000] text-[11px] bg-slate-900/90 rounded-lg p-2 space-y-0.5 border border-slate-700">
            <div><span className="text-yellow-400 font-bold">✕</span> simulator truth</div>
            <div><span className="text-cyan-400">●</span> siren: landmark TDOA</div>
            <div><span className="text-orange-400">●</span> siren: loudness fit</div>
            <div><span className="text-green-500">●</span> node (exact, admin only)</div>
            <div><span className="text-lime-400">- -</span> relay link (node → its relay)</div>
          </div>
        </div>
        <aside className="md:w-[420px] bg-slate-900 border-l border-slate-800 flex flex-col min-h-0">
          <nav className="flex flex-wrap gap-1 p-2 border-b border-slate-800">
            {tabs.map(([k, label]) => (
              <button key={k} onClick={() => setTab(k)}
                className={`px-3 py-1 rounded-md text-sm ${tab === k ? "bg-sky-600" : "bg-slate-800 hover:bg-slate-700"}`}>
                {label}
              </button>
            ))}
          </nav>
          <div className="flex-1 overflow-y-auto p-3">
            {tab === "simulator" && <SimulatorPanel mapCenter={picked ?? viewCenter} clearTruth={clearTruth} onNodesChanged={loadNodes} />}
            {tab === "nodes" && <NodesPanel nodes={adminNodes} reload={loadNodes} picked={picked}
              onFlash={(id) => { setFlashNode(id); setTab("flash"); }} />}
            {tab === "flash" && (
              <Suspense fallback={<p className="text-sm text-slate-400">Loading flasher…</p>}>
                <FlasherPanel nodes={adminNodes} preselect={flashNode} reload={loadNodesOnly} />
              </Suspense>
            )}
            {tab === "federation" && <FederationPanel />}
            {tab === "pairing" && <PairingPanel />}
            {tab === "settings" && <SettingsPanel picked={picked} onRecenter={setCenter} />}
            <h3 className="mt-6 mb-1 text-xs uppercase tracking-wider text-slate-400">Recent events</h3>
            <EventList events={events} cursor={cursor} onSelect={(e: TrackerEvent) => setCenter([e.lat, e.lon])} />
          </div>
        </aside>
      </div>
    </div>
  );
}
