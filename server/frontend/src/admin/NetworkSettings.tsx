// Settings for neighbour Bluetooth setup, the relay mesh and the WireGuard VPN.
import { useEffect, useState } from "react";
import { api } from "../api";

export interface NetSettings {
  ble_window_s: number;
  ble_window_mode: "open" | "master";
  ble_window_policy: "every_boot" | "unclaimed_only";
  ble_master_set: boolean;
  relay_enabled: boolean;
  relay_default: boolean;
  relay_max_hops: number;
  vpn_enabled: boolean;
  vpn_nodes_default: boolean;
  vpn_endpoint: string;
  vpn_port: number;
  vpn_subnet: string;
}

interface VpnStatus {
  enabled: boolean;
  sidecar_running: boolean;
  server_ip: string;
  subnet: string;
  public_key: string;
  endpoint: string | null;
  share_string: string;
}

export function NetworkSettings<T extends NetSettings>({ s, save }: { s: T; save: (p: Partial<T>) => void }) {
  const [master, setMaster] = useState("");
  const [endpoint, setEndpoint] = useState(s.vpn_endpoint);
  const [vpn, setVpn] = useState<VpnStatus | null>(null);
  useEffect(() => {
    const load = () => api<VpnStatus>("/api/admin/vpn").then(setVpn).catch(() => {});
    load();
    const t = window.setInterval(load, 10000);
    return () => window.clearInterval(t);
  }, [s.vpn_enabled]);

  return (
    <>
      <fieldset className="border border-slate-800 rounded-lg p-3 space-y-2 min-w-0">
        <legend className="px-1 text-slate-400">Bluetooth setup (neighbour kits)</legend>
        <label className="block">
          <span className="flex justify-between"><span>Pairing window after power-on</span><span>{s.ble_window_s} s</span></span>
          <input type="range" min={0} max={60} step={5} value={s.ble_window_s} className="w-full accent-sky-400"
            onChange={(e) => save({ ble_window_s: Number(e.target.value) } as Partial<T>)} />
        </label>
        <label className="block">During the window
          <select className="input mt-1" value={s.ble_window_mode}
            onChange={(e) => save({ ble_window_mode: e.target.value } as Partial<T>)}>
            <option value="open">no password needed</option>
            <option value="master">master password needed</option>
          </select>
        </label>
        <label className="block">Open pairing applies
          <select className="input mt-1" value={s.ble_window_policy}
            onChange={(e) => save({ ble_window_policy: e.target.value } as Partial<T>)}>
            <option value="every_boot">on every power-on</option>
            <option value="unclaimed_only">only until the node has an owner</option>
          </select>
        </label>
        {s.ble_window_mode === "open" && s.ble_window_policy === "every_boot" && (
          <p className="text-[11px] text-amber-300">
            Anyone in Bluetooth range when a node powers up (including after unplugging it) can reconfigure it during the window.
          </p>
        )}
        <div className="flex gap-2 items-center min-w-0">
          <input className="input min-w-0" type="password" placeholder={s.ble_master_set ? "Master password is set (type to change)" : "Set master Bluetooth password"}
            value={master} onChange={(e) => setMaster(e.target.value)} />
          <button className="btn-secondary" disabled={master.length < 8}
            onClick={() => { save({ ble_master_password: master } as unknown as Partial<T>); setMaster(""); }}>Save</button>
        </div>
        <p className="text-[11px] text-slate-500">
          The master password works at any time for recovery. Only a salted hash is stored and sent to nodes.
          After the window, a node accepts its sticker code, or the password its owner set in the app.
        </p>
      </fieldset>

      <fieldset className="border border-slate-800 rounded-lg p-3 space-y-2 min-w-0">
        <legend className="px-1 text-slate-400">Relay mesh (Wi-Fi extension between nodes)</legend>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={s.relay_enabled} onChange={(e) => save({ relay_enabled: e.target.checked } as Partial<T>)} />
          Let nodes extend Wi-Fi for other nodes
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={s.relay_default} disabled={!s.relay_enabled}
            onChange={(e) => save({ relay_default: e.target.checked } as Partial<T>)} />
          Allow every node by default (owners must still opt in from the app)
        </label>
        <label className="flex items-center gap-2">Max hops
          <input className="input !w-20" type="number" min={1} max={6} value={s.relay_max_hops}
            onChange={(e) => save({ relay_max_hops: Number(e.target.value) } as Partial<T>)} />
        </label>
        <p className="text-[11px] text-slate-500">
          The relay network is hidden and keyed to this server's nodes only. Phones and laptops can't join it. A relay
          node uses ~1–1.3 W instead of ~0.8 W.
        </p>
      </fieldset>

      <fieldset className="border border-slate-800 rounded-lg p-3 space-y-2 min-w-0">
        <legend className="px-1 text-slate-400">WireGuard VPN</legend>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={s.vpn_enabled} onChange={(e) => save({ vpn_enabled: e.target.checked } as Partial<T>)} />
          VPN on
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={s.vpn_nodes_default} disabled={!s.vpn_enabled}
            onChange={(e) => save({ vpn_nodes_default: e.target.checked } as Partial<T>)} />
          Nodes use the VPN by default (override per node in Nodes)
        </label>
        <div className="flex gap-2 min-w-0">
          <input className="input min-w-0" placeholder="Public address, e.g. sirens.example.org" value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)} onBlur={() => save({ vpn_endpoint: endpoint } as Partial<T>)} />
          <input className="input !w-24" type="number" value={s.vpn_port}
            onChange={(e) => save({ vpn_port: Number(e.target.value) } as Partial<T>)} />
        </div>
        {vpn && (
          <div className="text-[11px] space-y-0.5 text-slate-400">
            <div>Subnet {vpn.subnet} · server {vpn.server_ip}</div>
            <div>
              Helper container:{" "}
              {vpn.sidecar_running ? <span className="text-green-400">running</span>
                : <span className="text-amber-300">not running: start it with <code>docker compose --profile vpn up -d</code></span>}
            </div>
          </div>
        )}
        <p className="text-[11px] text-slate-500">
          Works across any ISPs. Forward UDP {s.vpn_port} on your router to this machine. Behind carrier-grade NAT
          (some mobile and satellite plans) you need a relay VPS or IPv6. See the wiki page "VPN".
        </p>
      </fieldset>
    </>
  );
}
