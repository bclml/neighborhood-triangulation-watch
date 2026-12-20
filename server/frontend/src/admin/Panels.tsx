// Admin panels: nodes, federation, app pairing, settings, update banner.
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";
import { api } from "../api";
import type { AdminNode } from "./AdminPage";

// ---------------------------------------------------------------- Nodes

export function NodesPanel({ nodes, reload, picked }: { nodes: AdminNode[]; reload: () => void; picked: [number, number] | null }) {
  const [name, setName] = useState("");
  const [indoor, setIndoor] = useState(false);
  const [created, setCreated] = useState<{ id: string; token: string } | null>(null);
  const [err, setErr] = useState("");

  const create = async () => {
    setErr("");
    try {
      const body: Record<string, unknown> = { name };
      if (indoor) {
        if (!picked) return setErr("Click the map to set the node's fallback address first.");
        body.fallback_lat = picked[0];
        body.fallback_lon = picked[1];
      }
      setCreated(await api("/api/admin/nodes", { method: "POST", body }));
      setName("");
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const del = async (id: string) => {
    if (!confirm(`Delete node ${id}? Its device token stops working.`)) return;
    await api(`/api/admin/nodes/${id}`, { method: "DELETE" });
    reload();
  };
  const real = nodes.filter((n) => !n.simulated);

  return (
    <div className="space-y-3">
      <div className="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-2">
        <h3 className="font-semibold text-sm">Register a node</h3>
        <input className="input" placeholder="Name (avoid street addresses)" value={name} onChange={(e) => setName(e.target.value)} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={indoor} onChange={(e) => setIndoor(e.target.checked)} />
          Indoor / no GPS: use a fixed address (click the map)
        </label>
        <button className="btn" disabled={!name} onClick={create}>Create node</button>
        <p className="text-[11px] text-slate-500">Phase 2 adds the browser flasher at <a className="underline" href="/flash">/flash</a>, which does this step and writes the token to the device for you.</p>
        {err && <p className="text-rose-400 text-sm">{err}</p>}
        {created && (
          <div className="text-xs bg-emerald-950 border border-emerald-800 rounded p-2 break-all">
            <div>Node <b>{created.id}</b> created. Device token (shown once):</div>
            <code className="block mt-1 text-emerald-300">{created.token}</code>
          </div>
        )}
      </div>
      <table className="w-full text-xs">
        <thead className="text-slate-400"><tr><th className="text-left">Node</th><th>GPS</th><th>PPS</th><th>FW</th><th></th></tr></thead>
        <tbody>
          {real.map((n) => (
            <tr key={n.id} className="border-t border-slate-800">
              <td className="py-1">
                <span className={n.online ? "text-green-400" : "text-slate-500"}>●</span> {n.name}
                <div className="text-slate-500">{n.id}{n.origin !== "local" ? " (federated)" : ""}</div>
              </td>
              <td className="text-center">{n.gps_lock ? "✓" : n.fallback_lat != null ? "addr" : "–"}</td>
              <td className="text-center">{n.pps_synced ? "✓" : "–"}</td>
              <td className="text-center">{n.firmware ?? "–"}</td>
              <td>{n.origin === "local" && <button className="text-rose-400" onClick={() => del(n.id)}>✕</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!real.length && <p className="text-sm text-slate-400">No real nodes yet.</p>}
    </div>
  );
}

// ----------------------------------------------------------- Federation

interface Peer {
  id: string; name: string; url: string | null; role: string; send_exact: boolean; enabled: boolean;
  has_outbound_key: boolean; last_ok: number | null; last_error: string | null;
}

export function FederationPanel() {
  const [data, setData] = useState<{ server_id: string; peers: Peer[] } | null>(null);
  const [form, setForm] = useState({ name: "", role: "peer", url: "", outbound_key: "", send_exact: false });
  const [newKey, setNewKey] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const load = () => api<{ server_id: string; peers: Peer[] }>("/api/admin/federation/peers").then(setData);
  useEffect(() => { load(); }, []);

  const add = async () => {
    setErr("");
    try {
      const r = await api<{ inbound_key: string | null }>("/api/admin/federation/peers", {
        method: "POST", body: { ...form, url: form.url || null, outbound_key: form.outbound_key || null },
      });
      setNewKey(r.inbound_key);
      setForm({ name: "", role: "peer", url: "", outbound_key: "", send_exact: false });
      load();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const patch = async (id: string, body: object) => { await api(`/api/admin/federation/peers/${id}`, { method: "PATCH", body }); load(); };
  const del = async (id: string) => { if (confirm("Remove this connection?")) { await api(`/api/admin/federation/peers/${id}`, { method: "DELETE" }); load(); } };
  const needsUrl = form.role !== "spoke";

  return (
    <div className="space-y-3 text-sm">
      <p className="text-xs text-slate-400">
        Connect neighbouring servers so boundary events can be triangulated together. This server's id:{" "}
        <code>{data?.server_id}</code>
      </p>
      <div className="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-2">
        <h3 className="font-semibold">Add connected server</h3>
        <input className="input" placeholder="Name, e.g. North Side server" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          <option value="peer">Peer: two-way sync</option>
          <option value="hub">Hub: we send up to a master area map</option>
          <option value="spoke">Spoke: they send to us (we are the hub)</option>
        </select>
        {needsUrl && <input className="input" placeholder="Their URL, e.g. https://north.example.org" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} />}
        {needsUrl && <input className="input" placeholder="Key they gave you" value={form.outbound_key} onChange={(e) => setForm({ ...form, outbound_key: e.target.value })} />}
        {needsUrl && (
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={form.send_exact} onChange={(e) => setForm({ ...form, send_exact: e.target.checked })} />
            <span>Trusted: share <b>exact</b> node coordinates (needed for joint TDOA). Leave off to share fuzzed positions only.</span>
          </label>
        )}
        <button className="btn" disabled={!form.name} onClick={add}>Add</button>
        {err && <p className="text-rose-400">{err}</p>}
        {newKey && (
          <div className="text-xs bg-emerald-950 border border-emerald-800 rounded p-2 break-all">
            Give this key to the other server's admin (shown once):
            <code className="block mt-1 text-emerald-300">{newKey}</code>
          </div>
        )}
      </div>
      {data?.peers.map((p) => (
        <div key={p.id} className="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-1">
          <div className="flex justify-between">
            <b>{p.name}</b>
            <span className="text-xs text-slate-400">{p.role}</span>
          </div>
          {p.url && <div className="text-xs text-slate-400 break-all">{p.url}</div>}
          <div className="text-xs">
            {p.last_error ? <span className="text-rose-400">Error: {p.last_error}</span>
              : p.last_ok ? <span className="text-green-400">OK {new Date(p.last_ok * 1000).toLocaleTimeString()}</span>
              : <span className="text-slate-500">No traffic yet</span>}
          </div>
          <div className="flex gap-3 text-xs">
            <label><input type="checkbox" checked={p.enabled} onChange={(e) => patch(p.id, { enabled: e.target.checked })} /> enabled</label>
            {p.role !== "spoke" && <label><input type="checkbox" checked={p.send_exact} onChange={(e) => patch(p.id, { send_exact: e.target.checked })} /> exact coords</label>}
            <button className="text-rose-400 ml-auto" onClick={() => del(p.id)}>remove</button>
          </div>
        </div>
      ))}
    </div>
  );
}

// -------------------------------------------------------------- Pairing

export function PairingPanel() {
  const [data, setData] = useState<{ qr_text: string; payload: { url: string; key: string } } | null>(null);
  const load = () => api<typeof data>("/api/admin/pairing").then(setData);
  useEffect(() => { load(); }, []);
  const rotate = async () => {
    if (!confirm("Make a new guest key? Phones paired with the old key will need to re-scan.")) return;
    setData(await api("/api/admin/guest-key/rotate", { method: "POST" }));
  };
  if (!data) return <p>Loading…</p>;
  return (
    <div className="space-y-3 text-sm">
      <p className="text-slate-300">Scan with the companion Android app to add this server.</p>
      <div className="bg-white p-4 rounded-lg inline-block">
        <QRCodeSVG value={data.qr_text} size={220} />
      </div>
      <div className="text-xs text-slate-400 break-all">URL: {data.payload.url}</div>
      <div className="text-xs text-slate-400">
        Web link for viewers (when the map is not public):{" "}
        <code className="break-all">{data.payload.url}/?key={data.payload.key}</code>
      </div>
      <button className="btn-secondary" onClick={rotate}>Rotate guest key</button>
    </div>
  );
}

// ------------------------------------------------------------- Settings

interface Settings {
  server_name: string; fuzz_radius_m: number; temperature_c: number; public_map_open: boolean;
  public_show_impulse_class: boolean; demo_center: [number, number] | null;
  update_check: boolean; auto_update_firmware: boolean; update_channel: "stable" | "beta";
  enabled_types: string[]; hidden_public_types: string[];
  fast_vehicle_kmh: number; public_show_fast_vehicles: boolean;
}

interface CatalogEntry { key: string; kind: string; label: string; public_default: boolean }

const KIND_TITLES: Record<string, string> = {
  impulse: "Bangs (pinpointed by TDOA)",
  siren: "Sirens",
  vehicle: "Vehicles (tracked while moving)",
  ambient: "Background and filters",
};

// Per-type switches: "Recognize" (server and nodes process it at all) and
// "Public" (shown on the public map / app). Admins always see recognized types.
function SoundTypes({ s, save }: { s: Settings; save: (p: Partial<Settings>) => void }) {
  const [cat, setCat] = useState<CatalogEntry[]>([]);
  useEffect(() => { api<CatalogEntry[]>("/api/public/catalog").then(setCat); }, []);
  const toggle = (list: string[], key: string, on: boolean) =>
    on ? [...new Set([...list, key])] : list.filter((k) => k !== key);
  return (
    <fieldset className="border border-slate-800 rounded-lg p-3 space-y-3">
      <legend className="px-1 text-slate-400">Sound types</legend>
      <p className="text-[11px] text-slate-500">
        Choose what this server recognizes and triangulates. Switched-off types are discarded, and nodes stop sending them.
      </p>
      {Object.keys(KIND_TITLES).map((kind) => (
        <div key={kind}>
          <div className="text-xs font-semibold text-slate-300 mb-1">{KIND_TITLES[kind]}</div>
          <table className="w-full text-xs">
            <tbody>
              {cat.filter((c) => c.kind === kind).map((c) => {
                const on = s.enabled_types.includes(c.key);
                const pub = !s.hidden_public_types.includes(c.key);
                return (
                  <tr key={c.key} className="border-t border-slate-800">
                    <td className="py-1">{c.label}</td>
                    <td className="text-right whitespace-nowrap">
                      <label className="mr-3"><input type="checkbox" checked={on}
                        onChange={(e) => save({ enabled_types: toggle(s.enabled_types, c.key, e.target.checked) })} /> Recognize</label>
                      <label className={on ? "" : "opacity-40"}><input type="checkbox" checked={pub} disabled={!on}
                        onChange={(e) => save({ hidden_public_types: toggle(s.hidden_public_types, c.key, !e.target.checked) })} /> Public</label>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ))}
      <label className="block">
        <span className="flex justify-between"><span>"Fast vehicle" threshold</span><span>{s.fast_vehicle_kmh} km/h</span></span>
        <input type="range" min={30} max={150} step={5} value={s.fast_vehicle_kmh} className="w-full accent-sky-400"
          onChange={(e) => save({ fast_vehicle_kmh: Number(e.target.value) })} />
        <span className="text-[11px] text-slate-500">Acoustic speed is a rough estimate (often ±30%). It's shown as "fast vehicle", never "speeding".</span>
      </label>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={s.public_show_fast_vehicles} onChange={(e) => save({ public_show_fast_vehicles: e.target.checked })} />
        Show fast-vehicle and street-racing tags publicly
      </label>
    </fieldset>
  );
}

export function SettingsPanel({ picked, onRecenter }: { picked: [number, number] | null; onRecenter: (c: [number, number]) => void }) {
  const [s, setS] = useState<Settings | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { api<Settings>("/api/admin/settings").then(setS); }, []);
  if (!s) return <p>Loading…</p>;
  const save = async (patch: Partial<Settings>) => {
    setS(await api<Settings>("/api/admin/settings", { method: "PUT", body: patch }));
    setSaved(true);
    setTimeout(() => setSaved(false), 1500);
  };
  return (
    <div className="space-y-4 text-sm">
      <label className="block">Server name
        <input className="input" value={s.server_name} onChange={(e) => setS({ ...s, server_name: e.target.value })}
          onBlur={() => save({ server_name: s.server_name })} />
      </label>
      <label className="block">
        <span className="flex justify-between"><span>Privacy radius for public node positions</span><span>{s.fuzz_radius_m} m</span></span>
        <input type="range" min={150} max={300} step={10} value={s.fuzz_radius_m} className="w-full accent-sky-400"
          onChange={(e) => setS({ ...s, fuzz_radius_m: Number(e.target.value) })}
          onMouseUp={() => save({ fuzz_radius_m: s.fuzz_radius_m })} onTouchEnd={() => save({ fuzz_radius_m: s.fuzz_radius_m })} />
      </label>
      <label className="block">Air temperature (°C), used for the speed of sound
        <input className="input" type="number" value={s.temperature_c} onChange={(e) => setS({ ...s, temperature_c: Number(e.target.value) })}
          onBlur={() => save({ temperature_c: s.temperature_c })} />
      </label>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={s.public_map_open} onChange={(e) => save({ public_map_open: e.target.checked })} />
        Anyone can view the live map (off = guest key required)
      </label>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={s.public_show_impulse_class} onChange={(e) => save({ public_show_impulse_class: e.target.checked })} />
        Show the exact bang type publicly (off = every bang shows as "Bang")
      </label>
      <div>
        <div>Default map centre: {s.demo_center ? s.demo_center.map((v) => v.toFixed(4)).join(", ") : "not set"}</div>
        <div className="flex gap-2 mt-1">
          <button className="btn-secondary" disabled={!picked} onClick={() => picked && save({ demo_center: picked })}>Use clicked point</button>
          {s.demo_center && <button className="btn-secondary" onClick={() => onRecenter(s.demo_center!)}>Go there</button>}
        </div>
      </div>
      <SoundTypes s={s} save={save} />
      <fieldset className="border border-slate-800 rounded-lg p-3 space-y-2">
        <legend className="px-1 text-slate-400">Automatic updates</legend>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={s.update_check} onChange={(e) => save({ update_check: e.target.checked })} />
          Check for new releases daily
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={s.auto_update_firmware} onChange={(e) => save({ auto_update_firmware: e.target.checked })} />
          Download verified node firmware and push it to nodes (OTA)
        </label>
        <label className="flex items-center gap-2">Channel
          <select className="input !w-auto" value={s.update_channel} onChange={(e) => save({ update_channel: e.target.value as Settings["update_channel"] })}>
            <option value="stable">Stable</option>
            <option value="beta">Beta (pre-releases)</option>
          </select>
        </label>
        <p className="text-[11px] text-slate-500">The server container itself is updated by the Watchtower service in docker-compose.yml.</p>
      </fieldset>
      {saved && <p className="text-green-400">Saved</p>}
    </div>
  );
}

// -------------------------------------------------------- Update banner

export function UpdateBanner() {
  const [u, setU] = useState<{ server_update: boolean; latest: string | null; latest_url?: string; server_version: string } | null>(null);
  useEffect(() => { api<typeof u>("/api/admin/updates").then(setU).catch(() => {}); }, []);
  if (!u?.server_update) return null;
  return (
    <div className="bg-sky-900 text-sky-100 text-sm px-4 py-1.5">
      Update available: {u.latest} (running {u.server_version}).{" "}
      {u.latest_url && <a className="underline" href={u.latest_url} target="_blank" rel="noreferrer">Release notes</a>}
      {" "}With Watchtower enabled it installs automatically tonight.
    </div>
  );
}
