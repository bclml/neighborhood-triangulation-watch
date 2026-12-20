// Side panel of recent events: confidence and node-count cards.
import { eventColor, eventTitle, MODE_LABELS, TrackerEvent } from "../api";

export default function EventList({ events, cursor, onSelect }: {
  events: TrackerEvent[];
  cursor: number;
  onSelect: (e: TrackerEvent) => void;
}) {
  // One row per siren track (latest fix), one row per impulse.
  const seenTracks = new Set<string>();
  const rows = events
    .filter((e) => e.created <= cursor + 1)
    .sort((a, b) => b.created - a.created)
    .filter((e) => {
      if (!e.track_id) return true;
      if (seenTracks.has(e.track_id)) return false;
      seenTracks.add(e.track_id);
      return true;
    })
    .slice(0, 40);

  if (!rows.length) return <p className="text-sm text-slate-400 p-3">No events in the last hour.</p>;
  return (
    <ul className="divide-y divide-slate-800">
      {rows.map((e) => (
        <li key={e.id}>
          <button onClick={() => onSelect(e)} className="w-full text-left px-3 py-2 hover:bg-slate-800/60">
            <div className="flex items-center justify-between">
              <span className="font-semibold" style={{ color: eventColor(e) }}>
                {eventTitle(e)}
              </span>
              <span className="text-xs text-slate-400">{new Date(e.created * 1000).toLocaleTimeString()}</span>
            </div>
            <div className="mt-1 flex gap-2 text-xs">
              <span className="bg-slate-800 rounded px-1.5 py-0.5">{Math.round(e.confidence * 100)}% conf.</span>
              <span className="bg-slate-800 rounded px-1.5 py-0.5">{e.node_count} nodes</span>
              <span className="bg-slate-800 rounded px-1.5 py-0.5">±{Math.round(e.uncertainty_m)} m</span>
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">{MODE_LABELS[e.mode]}</div>
          </button>
        </li>
      ))}
    </ul>
  );
}
