// Nodes panel: neighbour kits, stickers, owners, relay and VPN per node.
//
// Typical operator flow (see wiki "Neighbour Node Setup"):
//   1. "Create kits" -> N nodes with device tokens (shown once)
//   2. Flash each node ("Flash" tab, also at /flash) and print stickers
//   3. Hand nodes to neighbours; they set Wi-Fi from the app over Bluetooth
//   4. Watch them come online here: owner, link (Wi-Fi / relay), VPN state
import { useState } from "react";
import { api } from "../api";
import type { AdminNode } from "./AdminPage";

function linkText(n: AdminNode): string {
  if (n.uplink === "relay") return `via ${n.parent_node ?? "relay"} (${n.hops ?? "?"} hop${n.hops === 1 ? "" : "s"})`;
  if (n.uplink === "wifi") return n.relay_children ? `Wi-Fi · relaying ${n.relay_children}` : "Wi-Fi";
  return "–";
}

function vpnText(n: AdminNode): string {
  if (!n.vpn_active) return "off";
  if (n.vpn_handshake_age_s == null) return "waiting";
  return n.vpn_handshake_age_s < 180 ? "up" : `stale ${Math.round(n.vpn_handshake_age_s / 60)}m`;
}

export function NodesPanel({ nodes, reload, picked, onFlash }: {
  nodes: AdminNode[]; reload: () => void; picked: [number, number] | null; onFlash: (id: string) => void;
}) {
  const [count, setCount] = useState(5);
  const [prefix, setPrefix] = useState("Kit");
  const [created, setCreated] = useState<{ id: string; token: string; ble_name: string }[] | null>(null);
  const [manualName, setManualName] = useState("");
  const [indoor, setIndoor] = useState(false);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const createKits = async () => {
    setErr("");
    try {
      const r = await api<{ kits: { id: string; token: string; ble_name: string }[] }>("/api/admin/kits", {
        method: "POST", body: { count, name_prefix: prefix },
      });
      setCreated(r.kits);
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const createManual = async () => {
    setErr("");
    try {
      const body: Record<string, unknown> = { name: manualName };
      if (indoor) {
        if (!picked) return setErr("Click the map to set the node's fixed address first.");
        body.fallback_lat = picked[0];
        body.fallback_lon = picked[1];
      }
      const r = await api<{ id: string; token: string }>("/api/admin/nodes", { method: "POST", body });
      setCreated([{ ...r, ble_name: "" }]);
      setManualName("");
      reload();
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const patch = async (id: string, body: object) => {
    await api(`/api/admin/nodes/${id}`, { method: "PATCH", body });
    reload();
  };
  const act = async (id: string, path: string, confirmText: string) => {
    if (!confirm(confirmText)) return;
    await api(`/api/admin/nodes/${id}/${path}`, { method: "POST" });
    reload();
  };
  const del = async (id: string) => {
    if (!confirm(`Delete node ${id}? Its device token stops working.`)) return;
    await api(`/api/admin/nodes/${id}`, { method: "DELETE" });
    reload();
  };
  const downloadVpn = async (id: string) => {
    const text = await api<string>(`/api/admin/nodes/${id}/vpn-config`);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    a.download = `${id}-wg.conf`;
    a.click();
  };

  const real = nodes.filter((n) => !n.simulated && n.origin === "local");
  const remote = nodes.filter((n) => n.origin !== "local");

  return (
    <div className="space-y-3 text-sm">
      {/* --- kits --- */}
      <div className="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-2">
        <h3 className="font-semibold">Create kits for neighbours</h3>
        <p className="text-[11px] text-slate-400">
          Each kit is a node with a printable sticker. Neighbours plug it in, scan the sticker with the app, and enter their
          Wi-Fi over Bluetooth. The Wi-Fi password never reaches this server.
        </p>
        <div className="flex gap-2">
          <input className="input !w-20" type="number" min={1} max={50} value={count} onChange={(e) => setCount(Number(e.target.value))} />
          <input className="input" placeholder="Name prefix" value={prefix} onChange={(e) => setPrefix(e.target.value)} />
          <button className="btn" onClick={createKits}>Create</button>
        </div>
        {created && (
          <div className="text-xs bg-emerald-950 border border-emerald-800 rounded p-2 space-y-1 break-all">
            <div>Created. Device tokens are shown <b>once</b>. You don't need to copy them: the Flash tab issues a fresh token as it flashes each node.</div>
            {created.map((k) => (
              <div key={k.id}><b>{k.id}</b> {k.ble_name && `(${k.ble_name})`}: <code className="text-emerald-300">{k.token}</code></div>
            ))}
            <a className="underline" href={`/admin/stickers?ids=${created.map((k) => k.id).join(",")}`} target="_blank" rel="noreferrer">
              Print stickers for these →
            </a>
          </div>
        )}
        <details className="text-xs">
          <summary className="cursor-pointer text-slate-400">Add a single node manually</summary>
          <div className="space-y-2 mt-2">
            <input className="input" placeholder="Name (avoid street addresses)" value={manualName} onChange={(e) => setManualName(e.target.value)} />
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={indoor} onChange={(e) => setIndoor(e.target.checked)} />
              Indoor / no GPS: use a fixed address (click the map)
            </label>
            <button className="btn" disabled={!manualName} onClick={createManual}>Create node</button>
          </div>
        </details>
        {err && <p className="text-rose-400">{err}</p>}
      </div>

      <div className="flex justify-between items-center">
        <h3 className="font-semibold">Nodes ({real.length})</h3>
        {real.length > 0 && <a className="text-xs underline text-sky-400" href="/admin/stickers" target="_blank" rel="noreferrer">Print all stickers</a>}
      </div>

      {/* --- node list --- */}
      <div className="space-y-1">
        {real.map((n) => (
          <div key={n.id} className="bg-slate-950 border border-slate-800 rounded-lg">
            <button className="w-full text-left px-3 py-2 text-xs" onClick={() => setOpen(open === n.id ? null : n.id)}>
              <div className="flex justify-between">
                <span><span className={n.online ? "text-green-400" : "text-slate-500"}>●</span> <b>{n.name}</b></span>
                <span className="text-slate-500">{n.id}</span>
              </div>
              <div className="flex flex-wrap gap-x-3 text-slate-400 mt-0.5">
                <span>{n.claimed ? `Owner: ${n.owner_label ?? "claimed"}` : "Not handed out"}</span>
                <span>GPS {n.gps_lock ? "✓" : n.fallback_lat != null ? "addr" : "–"}</span>
                <span>PPS {n.pps_synced ? "✓" : "–"}</span>
                <span>Link: {linkText(n)}</span>
                <span>VPN: {vpnText(n)}</span>
                {n.owner_types && <span>Types: {n.owner_types.length} chosen by owner</span>}
              </div>
            </button>
            {open === n.id && (
              <div className="border-t border-slate-800 p-3 space-y-2 text-xs">
                <div className="flex flex-wrap gap-3">
                  <label>
                    VPN{" "}
                    <select className="input !w-auto !py-1" value={n.vpn_enabled == null ? "default" : n.vpn_enabled ? "on" : "off"}
                      onChange={(e) => e.target.value === "default"
                        ? patch(n.id, { clear_vpn_override: true })
                        : patch(n.id, { vpn_enabled: e.target.value === "on" })}>
                      <option value="default">server default</option>
                      <option value="on">on</option>
                      <option value="off">off</option>
                    </select>
                  </label>
                  <label>
                    May relay{" "}
                    <select className="input !w-auto !py-1" value={n.relay_admin == null ? "default" : n.relay_admin ? "on" : "off"}
                      onChange={(e) => e.target.value === "default"
                        ? patch(n.id, { clear_relay_override: true })
                        : patch(n.id, { relay_admin: e.target.value === "on" })}>
                      <option value="default">server default</option>
                      <option value="on">allowed</option>
                      <option value="off">blocked</option>
                    </select>
                  </label>
                </div>
                <div className="text-slate-400">
                  Relaying: {n.relay_allowed ? "active (admin + owner agreed)" : n.relay_owner ? "owner agreed, admin blocked" : "owner hasn't opted in"}
                  {n.firmware && <> · Firmware {n.firmware}</>}
                </div>
                <div className="flex flex-wrap gap-2">
                  <button className="btn-secondary !py-1" onClick={() => onFlash(n.id)}>Flash</button>
                  <a className="btn-secondary !py-1" href={`/admin/stickers?ids=${n.id}`} target="_blank" rel="noreferrer">Sticker</a>
                  <button className="btn-secondary !py-1" onClick={() => downloadVpn(n.id)}>VPN config</button>
                  {n.claimed && <button className="btn-secondary !py-1" onClick={() => act(n.id, "release", "Remove the current owner? Their app loses access to this node.")}>Release owner</button>}
                  <button className="btn-secondary !py-1" onClick={() => act(n.id, "rotate-codes", "Make a new sticker code and claim code? You will need to reprint the sticker.")}>New codes</button>
                  <button className="btn-secondary !py-1 text-rose-300" onClick={() => del(n.id)}>Delete</button>
                </div>
              </div>
            )}
          </div>
        ))}
        {!real.length && <p className="text-slate-400">No real nodes yet. Create kits above, or use the Simulator.</p>}
      </div>

      {remote.length > 0 && (
        <p className="text-xs text-slate-500">{remote.length} node(s) from federated servers are also contributing.</p>
      )}
    </div>
  );
}
