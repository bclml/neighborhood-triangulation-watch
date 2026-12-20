// 1-hour replay slider. Dragging left scrubs back in time; the "Live"
// button (or dragging to the far right) returns to real time.
interface Props {
  cursor: number;          // unix seconds being shown
  live: boolean;
  onChange: (t: number, live: boolean) => void;
  historySeconds: number;
}

export default function Timeline({ cursor, live, onChange, historySeconds }: Props) {
  const now = Date.now() / 1000;
  const minsAgo = Math.round((now - cursor) / 60);
  return (
    <div className="flex items-center gap-3 bg-slate-900/90 backdrop-blur px-4 py-2 rounded-xl border border-slate-700">
      <span className="text-xs text-slate-400 w-16">-{Math.round(historySeconds / 60)} min</span>
      <input
        aria-label="Replay time"
        type="range"
        className="flex-1 accent-sky-400"
        min={-historySeconds}
        max={0}
        step={5}
        value={live ? 0 : Math.round(cursor - now)}
        onChange={(e) => {
          const off = Number(e.target.value);
          onChange(now + off, off >= -5);
        }}
      />
      <button
        onClick={() => onChange(Date.now() / 1000, true)}
        className={`text-xs font-semibold px-3 py-1 rounded-full ${live ? "bg-rose-600" : "bg-slate-700 hover:bg-slate-600"}`}
      >
        {live ? "● LIVE" : `${minsAgo} min ago · Go live`}
      </button>
    </div>
  );
}
