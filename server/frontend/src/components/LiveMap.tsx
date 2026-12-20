// The Leaflet map with every live layer.
//
// Layers (bottom to top):
//   1. OpenStreetMap tiles
//   2. Sensor nodes (fuzzed for the public, exact for admins)
//   3. Heatmap circles for events that couldn't be pinpointed
//   4. Impulse events: expanding rings + uncertainty circle
//   5. Siren tracks: fading trail + icon with heading arrow
//   6. Admin only: simulator ground truth, per-method siren fixes
//
// `cursor` is the replay time (unix seconds). In live mode it is "now".
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useMemo, useState } from "react";
import { Circle, CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";
import { eventColor, eventTitle, MODE_LABELS, PublicNode, TrackerEvent } from "../api";
import type { SimTruth } from "../useLive";

const IMPULSE_VISIBLE_S = 120;   // bangs stay on the map 2 min after they happen
const TRACK_VISIBLE_S = 30;      // a moving track disappears 30 s after its last fix
const AMBIENT_VISIBLE_S = 60;
const RING_PERIOD_MS = 2200;

export interface RelayLink {
  child: string;
  parent: string;
  hops: number | null;
  from: [number, number];
  to: [number, number];
}

interface Props {
  events: TrackerEvent[];
  nodes: PublicNode[];
  adminNodes?: { lat: number | null; lon: number | null; name: string; id: string; online: boolean }[];
  truth?: SimTruth[];
  cursor: number;
  center: [number, number];
  onMapClick?: (lat: number, lon: number) => void;
  onCenterChange?: (lat: number, lon: number) => void;
  showMethods?: boolean;
  relayLinks?: RelayLink[];   // admin only: which node relays through which
}

function ExpandingRing({ lat, lon, color, maxRadius }: { lat: number; lon: number; color: string; maxRadius: number }) {
  // Animate radius 0 -> maxRadius with fading opacity, repeating.
  const [phase, setPhase] = useState(0);
  useEffect(() => {
    let raf = 0;
    const start = performance.now();
    const step = (t: number) => {
      setPhase(((t - start) % RING_PERIOD_MS) / RING_PERIOD_MS);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, []);
  return (
    <Circle
      center={[lat, lon]}
      radius={Math.max(phase * maxRadius, 1)}
      pathOptions={{ color, weight: 3, opacity: 1 - phase, fill: false }}
      interactive={false}
    />
  );
}

// Moving-source icon: siren (pulsing) or vehicle, with a heading arrow.
function trackIcon(e: TrackerEvent): L.DivIcon {
  const color = eventColor(e);
  const heading = e.heading_deg;
  const arrow =
    heading == null
      ? ""
      : `<div style="position:absolute;left:50%;top:50%;width:0;height:0;transform:translate(-50%,-50%) rotate(${heading}deg) translateY(-22px);
           border-left:7px solid transparent;border-right:7px solid transparent;border-bottom:12px solid ${color}"></div>`;
  const siren = e.kind === "siren";
  return L.divIcon({
    className: "",
    iconSize: [36, 36],
    iconAnchor: [18, 18],
    html: `<div style="position:relative;width:36px;height:36px">
             ${arrow}
             <div class="${siren ? "siren-pulse" : ""}" style="position:absolute;inset:6px;border-radius:9999px;background:${color};
               border:3px solid #f8fafc;box-shadow:0 0 12px ${color};display:flex;align-items:center;justify-content:center;
               font-size:13px">${siren ? "🚨" : "🚗"}</div>
           </div>`,
  });
}

const truthIcon = L.divIcon({
  className: "",
  iconSize: [16, 16],
  iconAnchor: [8, 8],
  html: `<div style="color:#facc15;font-weight:900;font-size:16px;line-height:16px;text-shadow:0 0 3px #000">✕</div>`,
});

function ClickCapture({ onMapClick, onCenterChange }: Pick<Props, "onMapClick" | "onCenterChange">) {
  const map = useMapEvents({
    click: (e) => onMapClick?.(e.latlng.lat, e.latlng.lng),
    moveend: () => {
      const c = map.getCenter();
      onCenterChange?.(c.lat, c.lng);
    },
  });
  return null;
}

// Where the map starts on a server with no nodes or events yet: a world view,
// not street zoom over an empty spot.
export const FALLBACK_CENTER: [number, number] = [30, -40];
const WORLD_ZOOM = 2;
const STREET_ZOOM = 15;
const isFallback = (c: [number, number]) => c[0] === FALLBACK_CENTER[0] && c[1] === FALLBACK_CENTER[1];

function Recenter({ center }: { center: [number, number] }) {
  const map = useMap();
  useEffect(() => {
    // Coming from the world view to real data: zoom in to street level.
    if (isFallback(center)) map.setView(center, WORLD_ZOOM);
    else map.setView(center, map.getZoom() < 10 ? STREET_ZOOM : map.getZoom());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center[0], center[1]]);
  return null;
}

export default function LiveMap(p: Props) {
  const visible = useMemo(() => p.events.filter((e) => e.created <= p.cursor + 1), [p.events, p.cursor]);

  const impulses = visible.filter((e) => e.kind === "impulse" && p.cursor - e.created < IMPULSE_VISIBLE_S);

  // Latest fix per moving track (sirens and vehicles).
  const tracks = useMemo(() => {
    const byTrack = new Map<string, TrackerEvent>();
    for (const e of visible) {
      if (!e.track_id || p.cursor - e.created > TRACK_VISIBLE_S) continue;
      const prev = byTrack.get(e.track_id);
      if (!prev || e.created > prev.created) byTrack.set(e.track_id, e);
    }
    return [...byTrack.values()];
  }, [visible, p.cursor]);
  const heatOnly = visible.filter((e) => e.mode === "heatmap" && p.cursor - e.created < IMPULSE_VISIBLE_S);
  // Stationary continuous sounds (car alarm, construction, thunder...).
  const stationary = visible.filter(
    (e) => (e.kind === "ambient" || (e.kind === "vehicle" && !e.track_id)) && p.cursor - e.created < AMBIENT_VISIBLE_S,
  );
  const recentTruth = (p.truth ?? []).filter((t) => t.t <= p.cursor && p.cursor - t.t < IMPULSE_VISIBLE_S);

  return (
    <MapContainer center={p.center} zoom={isFallback(p.center) ? WORLD_ZOOM : STREET_ZOOM} className="h-full w-full" preferCanvas>
      {/* OpenStreetMap's standard tiles (no a/b/c subdomains: OSM retired those). */}
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={19}
      />
      {isFallback(p.center) && (
        <div className="leaflet-top leaflet-left !left-1/2 !top-1/3 -translate-x-1/2 pointer-events-none">
          <div className="bg-slate-900/90 border border-slate-700 rounded-lg px-4 py-2 text-sm text-slate-200 text-center">
            No sensors on this server yet.<br />
            <span className="text-xs text-slate-400">The map moves to your neighbourhood when the first node reports.</span>
          </div>
        </div>
      )}
      <Recenter center={p.center} />
      <ClickCapture onMapClick={p.onMapClick} onCenterChange={p.onCenterChange} />

      {/* Relay mesh links (admin only, exact positions) */}
      {(p.relayLinks ?? []).map((l) => (
        <Polyline key={`${l.child}-${l.parent}`} positions={[l.from, l.to]}
          pathOptions={{ color: "#a3e635", weight: 2, dashArray: "6 6", opacity: 0.8 }}>
          <Tooltip>{l.child} relays through {l.parent}</Tooltip>
        </Polyline>
      ))}

      {/* Sensor nodes */}
      {(p.adminNodes ?? []).map((n) =>
        n.lat != null && n.lon != null ? (
          <CircleMarker key={n.id} center={[n.lat, n.lon]} radius={5}
            pathOptions={{ color: n.online ? "#22c55e" : "#64748b", fillOpacity: 0.9, weight: 1 }}>
            <Tooltip>{n.name} (exact)</Tooltip>
          </CircleMarker>
        ) : null,
      )}
      {!p.adminNodes &&
        p.nodes.map((n, i) => (
          <CircleMarker key={i} center={[n.lat, n.lon]} radius={4}
            pathOptions={{ color: n.online ? (n.synced ? "#22c55e" : "#eab308") : "#64748b", fillOpacity: 0.7, weight: 1 }}>
            <Tooltip>Sensor (position approximate for privacy)</Tooltip>
          </CircleMarker>
        ))}

      {/* Heatmap fallback circles */}
      {heatOnly.flatMap((e) =>
        e.heat.map((h, i) => (
          <Circle key={`${e.id}-h${i}`} center={[h.lat, h.lon]} radius={h.radius_m} interactive={false}
            pathOptions={{ color: eventColor(e), weight: 0, fillOpacity: 0.08 }} />
        )),
      )}

      {/* Impulse events */}
      {impulses.map((e) => {
        const color = eventColor(e);
        const fresh = p.cursor - e.created < 20;
        return (
          <div key={e.id}>
            {fresh && <ExpandingRing lat={e.lat} lon={e.lon} color={color} maxRadius={Math.max(250, e.uncertainty_m * 3)} />}
            <Circle center={[e.lat, e.lon]} radius={Math.max(e.uncertainty_m, 5)}
              pathOptions={{ color, weight: 1, dashArray: "4 4", fillOpacity: 0.1 }} />
            <CircleMarker center={[e.lat, e.lon]} radius={7} pathOptions={{ color: "#fff", fillColor: color, fillOpacity: 1, weight: 2 }}>
              <Popup>
                <EventCard e={e} />
              </Popup>
            </CircleMarker>
          </div>
        );
      })}

      {/* Stationary continuous sounds */}
      {stationary.map((e) => (
        <CircleMarker key={e.id} center={[e.lat, e.lon]} radius={8}
          pathOptions={{ color: "#fff", fillColor: eventColor(e), fillOpacity: 0.85, weight: 1, dashArray: "2 3" }}>
          <Popup><EventCard e={e} /></Popup>
        </CircleMarker>
      ))}

      {/* Moving tracks: sirens and vehicles */}
      {tracks.map((e) => {
        const trail = e.trail ?? [];
        const pos: [number, number] = [e.track_lat ?? e.lat, e.track_lon ?? e.lon];
        return (
          <div key={e.track_id}>
            {trail.slice(1).map((pt, i) => (
              // Older segments fade out: opacity rises toward the newest point.
              <Polyline key={i} positions={[trail[i], pt]} interactive={false}
                pathOptions={{ color: eventColor(e), weight: 5, opacity: 0.1 + 0.8 * ((i + 1) / trail.length) }} />
            ))}
            <Marker position={pos} icon={trackIcon(e)}>
              <Popup>
                <EventCard e={e} />
              </Popup>
            </Marker>
            {p.showMethods &&
              Object.entries(e.methods ?? {}).map(([m, r]) => (
                <CircleMarker key={m} center={[r.lat, r.lon]} radius={5}
                  pathOptions={{ color: m === "loudness" ? "#f97316" : "#22d3ee", fillOpacity: 0.9, weight: 1 }}>
                  <Tooltip>{MODE_LABELS[m as TrackerEvent["mode"]] ?? m} ±{Math.round(r.uncertainty_m)} m</Tooltip>
                </CircleMarker>
              ))}
          </div>
        );
      })}

      {/* Simulator ground truth (admin only) */}
      {recentTruth.map((t, i) => (
        <Marker key={`t${i}`} position={[t.lat, t.lon]} icon={truthIcon} interactive={false} />
      ))}
    </MapContainer>
  );
}

export function EventCard({ e }: { e: TrackerEvent }) {
  return (
    <div className="text-slate-900 text-sm space-y-0.5 min-w-[180px]">
      <div className="font-bold" style={{ color: eventColor(e) }}>
        {eventTitle(e)}
        {e.siren_pattern ? ` (${e.siren_pattern})` : ""}
      </div>
      <div>{new Date(e.created * 1000).toLocaleTimeString()}</div>
      <div>Method: {MODE_LABELS[e.mode]}</div>
      <div>Confidence: {Math.round(e.confidence * 100)}%</div>
      <div>
        Nodes: {e.node_count} ({e.synced_count} GPS-synced)
      </div>
      <div>Accuracy: ±{Math.round(e.uncertainty_m)} m</div>
      {e.speed_kmh != null && <div>Speed estimate: ~{e.speed_kmh} km/h (rough)</div>}
    </div>
  );
}
