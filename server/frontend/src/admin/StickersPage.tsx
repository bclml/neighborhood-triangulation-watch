// Printable QR stickers for neighbour kits.  /admin/stickers?ids=a,b,c
//
// Layout: 3 x N grid of ~6 cm square stickers; use the browser's Print
// (Ctrl/Cmd+P). The QR holds the Bluetooth name, sticker code, node id,
// server URL and claim code (see server/app/kits.py `sticker`).
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";
import { api } from "../api";

interface Sticker {
  node_id: string;
  label: string;
  ble_name: string;
  code: string;
  qr_text: string;
}

export default function StickersPage() {
  const [stickers, setStickers] = useState<Sticker[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    const ids = new URLSearchParams(location.search).get("ids") ?? "";
    api<Sticker[]>(`/api/admin/stickers?ids=${encodeURIComponent(ids)}`).then(setStickers).catch((e) => setErr(e.message));
  }, []);

  if (err) return <p className="p-6">Log in as admin first. ({err})</p>;
  if (!stickers) return <p className="p-6">Loading…</p>;
  return (
    <div className="bg-white text-slate-900 min-h-screen">
      <div className="print:hidden p-4 flex gap-3 items-center bg-slate-100 border-b">
        <button className="btn" onClick={() => window.print()}>Print {stickers.length} sticker(s)</button>
        <span className="text-sm text-slate-600">Keep these private until handed out: anyone with a sticker can claim that node.</span>
      </div>
      <div className="flex flex-wrap gap-4 p-6 print:p-0">
        {stickers.map((s) => (
          <div key={s.node_id} className="border-2 border-dashed border-slate-300 rounded-xl p-3 flex flex-col items-center text-center break-inside-avoid"
            style={{ width: "6.2cm" }}>
            <div className="text-[11px] font-bold tracking-wide">NEIGHBORHOOD TRIANGULATION WATCH</div>
            <QRCodeSVG value={s.qr_text} size={150} level="M" className="my-2" />
            <div className="text-[11px] leading-tight">
              1. Plug in · 2. Open the app · 3. Scan this code
            </div>
            <div className="mt-1 font-mono text-sm font-bold">{s.ble_name}</div>
            <div className="font-mono text-[11px]">Bluetooth code: {s.code}</div>
            <div className="text-[9px] text-slate-500 mt-1">{s.node_id} · Not an emergency service</div>
          </div>
        ))}
      </div>
    </div>
  );
}
