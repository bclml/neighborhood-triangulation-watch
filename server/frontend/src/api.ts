// API client + shared types.
//
// NOTE FOR CONTRIBUTORS: these types mirror the JSON built in
// server/app/engine.py (`_base_event`, `_solve_impulse`, `_solve_siren`).
// Change both sides together. Fields marked "admin only" are stripped by
// engine.public_view() before they reach public viewers.

// Keep in sync with server/app/catalog.py.
export type EventType =
  | "gunshot" | "firework" | "backfire" | "flash_bang" | "explosion" | "crash" | "impulsive_bang"
  | "siren"
  | "loud_exhaust" | "tire_squeal" | "car_horn" | "car_alarm" | "vehicle_passby"
  | "construction" | "dog_bark" | "thunder" | "train" | "aircraft" | "helicopter";

export type EventKind = "impulse" | "siren" | "vehicle" | "ambient";

export interface HeatCircle {
  lat: number;
  lon: number;
  radius_m: number;
  node_id?: string; // admin only
}

export interface MethodResult {
  lat: number;
  lon: number;
  uncertainty_m: number;
  confidence: number;
  nodes: number;
}

export interface TrackerEvent {
  id: string;
  kind: EventKind;
  event_type: EventType;
  mode: "tdoa" | "landmark_tdoa" | "loudness" | "heatmap";
  lat: number;
  lon: number;
  uncertainty_m: number;
  confidence: number;
  node_count: number;
  synced_count: number;
  t_us: number;
  created: number; // unix seconds
  heat: HeatCircle[];
  node_ids?: string[]; // admin only
  tdoa?: { rms_m: number; hdop: number; inliers: string[]; outliers: string[] }; // admin only
  methods?: Record<string, MethodResult>;
  siren_pattern?: string | null;
  track_id?: string;
  heading_deg?: number | null;
  speed_mps?: number;
  track_lat?: number;
  track_lon?: number;
  trail?: [number, number][];
  speed_kmh?: number | null;
  tags?: ("fast_vehicle" | "street_racing")[];
}

export interface PublicNode {
  lat: number;
  lon: number;
  synced: boolean;
  online: boolean;
  remote: boolean;
  simulated: boolean;
}

export interface ServerInfo {
  server_name: string;
  server_id: string;
  needs_setup: boolean;
  public_map_open: boolean;
  demo_center: [number, number] | null;
  fuzz_radius_m: number;
  terms_version: string;
  history_seconds: number;
  version: string;
}

const TOKEN_KEY = "tracker_admin_token";

// Guest key from the URL (?key=...) or remembered from a previous visit.
function guestKey(): string | null {
  const k = new URLSearchParams(location.search).get("key");
  if (k) localStorage.setItem("tracker_guest_key", k);
  return k ?? localStorage.getItem("tracker_guest_key");
}

export const session = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  set(token: string | null) {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  const sep = path.includes("?") ? "&" : "?";
  const key = guestKey();
  const url = path.startsWith("/api/public") && key ? `${path}${sep}key=${encodeURIComponent(key)}` : path;
  const res = await fetch(url, {
    method: opts.method ?? "GET",
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 401 && path.startsWith("/api/admin")) session.set(null);
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("json") ? res.json() : res.text()) as Promise<T>;
}

export function liveSocketUrl(): string {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const params = new URLSearchParams();
  if (session.token) params.set("token", session.token);
  const key = guestKey();
  if (key) params.set("key", key);
  return `${proto}://${location.host}/ws/live?${params}`;
}

export const EVENT_COLORS: Record<EventType, string> = {
  gunshot: "#ef4444",
  firework: "#a855f7",
  backfire: "#fb923c",
  flash_bang: "#fde047",
  explosion: "#dc2626",
  crash: "#f43f5e",
  impulsive_bang: "#f59e0b",
  siren: "#38bdf8",
  loud_exhaust: "#84cc16",
  tire_squeal: "#e879f9",
  car_horn: "#2dd4bf",
  car_alarm: "#facc15",
  vehicle_passby: "#94a3b8",
  construction: "#d97706",
  dog_bark: "#a3a3a3",
  thunder: "#818cf8",
  train: "#64748b",
  aircraft: "#64748b",
  helicopter: "#64748b",
};

export const EVENT_LABELS: Record<EventType, string> = {
  gunshot: "Gunshot",
  firework: "Firework",
  backfire: "Car backfire",
  flash_bang: "Flash bang",
  explosion: "Explosion",
  crash: "Crash impact",
  impulsive_bang: "Bang",
  siren: "Siren",
  loud_exhaust: "Loud muffler",
  tire_squeal: "Squealing tires",
  car_horn: "Car horn",
  car_alarm: "Car alarm",
  vehicle_passby: "Vehicle",
  construction: "Construction",
  dog_bark: "Dog barking",
  thunder: "Thunder",
  train: "Train",
  aircraft: "Aircraft",
  helicopter: "Helicopter",
};

// Display title including derived tags. Never says "speeding": the speed is
// an acoustic estimate, not evidence (see TERMS_OF_USE.md).
export function eventTitle(e: TrackerEvent): string {
  const base = EVENT_LABELS[e.event_type] ?? e.event_type;
  const tags = e.tags ?? [];
  const speed = e.speed_kmh != null ? ` (~${e.speed_kmh} km/h)` : "";
  if (tags.includes("street_racing")) return `Possible street racing${speed}`;
  if (tags.includes("fast_vehicle")) return `Fast vehicle${speed}`;
  return base;
}

export function eventColor(e: TrackerEvent): string {
  if (e.tags?.includes("street_racing")) return "#f43f5e";
  if (e.tags?.includes("fast_vehicle")) return "#f97316";
  return EVENT_COLORS[e.event_type] ?? "#e2e8f0";
}

export const MODE_LABELS: Record<TrackerEvent["mode"], string> = {
  tdoa: "TDOA pinpoint",
  landmark_tdoa: "Pitch-landmark TDOA",
  loudness: "Loudness fit",
  heatmap: "Heatmap (approx.)",
};
