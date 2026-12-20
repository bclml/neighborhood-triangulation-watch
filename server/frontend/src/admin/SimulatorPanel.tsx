// Admin simulator panel: start virtual-node scenarios and see each
// localization method's error against ground truth.
import { useEffect, useState } from "react";
import { api } from "../api";

interface SimStatus {
  running: boolean;
  scenario: string | null;
  injected: number;
  dropped: number;
  events_scored: number;
  errors: Record<string, { n: number; median_m: number; mean_m: number; max_m: number }>;
  scenarios?: Record<string, string>;
}

const METHOD_NAMES: Record<string, string> = {
  tdoa: "TDOA pinpoint",
  heatmap: "Heatmap fallback",
  landmark_tdoa: "Siren: pitch-landmark TDOA",
  loudness: "Siren: loudness fit",
  tracker: "Siren: smoothed track",
};

export default function SimulatorPanel({ mapCenter, clearTruth, onNodesChanged }: {
  mapCenter: [number, number];
  clearTruth: () => void;
  onNodesChanged: () => void;
}) {
  const [p, setP] = useState({
    scenario: "siren",
    node_count: 10,
    spread_m: 700,
    synced_fraction: 1,
    timing_jitter_ms: 0.5,
    echo_probability: 0.1,
    packet_loss: 0.03,
    federation_split: false,
  });
  const [status, setStatus] = useState<SimStatus | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    const poll = () => api<SimStatus>("/api/admin/simulator/status").then(setStatus).catch(() => {});
    poll();
    const t = window.setInterval(poll, 1500);
    return () => window.clearInterval(t);
  }, []);

  const start = async () => {
    setErr("");
    clearTruth();
    try {
      setStatus(await api("/api/admin/simulator/start", {
        method: "POST",
        body: { ...p, center_lat: mapCenter[0], center_lon: mapCenter[1] },
      }));
      onNodesChanged();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const stop = async () => setStatus(await api("/api/admin/simulator/stop", { method: "POST" }));
  const clear = async () => {
    await api("/api/admin/simulator/nodes", { method: "DELETE" });
    clearTruth();
    onNodesChanged();
  };

  const num = (k: keyof typeof p, label: string, min: number, max: number, step: number, hint?: string) => (
    <label className="block text-sm">
      <span className="flex justify-between"><span>{label}</span><span className="text-slate-400">{String(p[k])}</span></span>
      <input type="range" min={min} max={max} step={step} value={Number(p[k])} className="w-full accent-sky-400"
        onChange={(e) => setP({ ...p, [k]: Number(e.target.value) })} />
      {hint && <span className="text-[11px] text-slate-500">{hint}</span>}
    </label>
  );

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400">
        Runs virtual GPS-synced nodes around the map centre ({mapCenter[0].toFixed(4)}, {mapCenter[1].toFixed(4)}).
        Click the map to pick a different centre. Yellow ✕ marks show where the sound really was.
      </p>
      <label className="block text-sm">Scenario
        <select className="input mt-1" value={p.scenario} onChange={(e) => setP({ ...p, scenario: e.target.value })}>
          {Object.entries(status?.scenarios ?? { siren: "Emergency vehicle" }).map(([k, d]) => (
            <option key={k} value={k}>{k.replace(/_/g, " ")}: {d}</option>
          ))}
        </select>
      </label>
      {num("node_count", "Virtual nodes", 4, 20, 1)}
      {num("spread_m", "Node spread (m)", 200, 1400, 50)}
      {num("synced_fraction", "Fraction with GPS/PPS sync", 0, 1, 0.1, "Unsynced nodes can only feed the heatmap fallback.")}
      {num("timing_jitter_ms", "Onset timing jitter (ms)", 0, 10, 0.1)}
      {num("echo_probability", "Echo probability", 0, 0.6, 0.05, "Chance a node locks onto a building echo (RANSAC should reject it).")}
      {num("packet_loss", "Packet loss", 0, 0.4, 0.01)}
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={p.federation_split} onChange={(e) => setP({ ...p, federation_split: e.target.checked })} />
        Half the nodes belong to a simulated neighbouring server (tests federation)
      </label>
      <div className="flex gap-2">
        <button className="btn flex-1" onClick={start}>{status?.running ? "Restart" : "Start"}</button>
        <button className="btn-secondary" onClick={stop} disabled={!status?.running}>Stop</button>
        <button className="btn-secondary" onClick={clear}>Remove virtual nodes</button>
      </div>
      {err && <p className="text-rose-400 text-sm">{err}</p>}
      {status && (
        <div className="bg-slate-950 rounded-lg p-3 text-sm space-y-2 border border-slate-800">
          <div className="flex justify-between">
            <span>{status.running ? `Running: ${status.scenario}` : "Idle"}</span>
            <span className="text-slate-400">{status.injected} sent · {status.dropped} lost · {status.events_scored} scored</span>
          </div>
          {Object.keys(status.errors).length > 0 && (
            <table className="w-full text-xs">
              <thead className="text-slate-400">
                <tr><th className="text-left">Method</th><th>n</th><th>median</th><th>mean</th><th>max</th></tr>
              </thead>
              <tbody>
                {Object.entries(status.errors).map(([m, e]) => (
                  <tr key={m}>
                    <td>{METHOD_NAMES[m] ?? m}</td>
                    <td className="text-center">{e.n}</td>
                    <td className="text-center">{e.median_m} m</td>
                    <td className="text-center">{e.mean_m} m</td>
                    <td className="text-center">{e.max_m} m</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
