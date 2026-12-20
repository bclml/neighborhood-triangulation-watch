// Legal notices shown to everyone.
//
// NOTE FOR CONTRIBUTORS: the emergency notice must stay visible on every
// public screen. This system is informational only and must never look
// like a replacement for calling emergency services.
import { useEffect, useState } from "react";
import { api } from "../api";

export function EmergencyNotice() {
  return (
    <div className="text-[11px] leading-tight text-amber-200 bg-amber-950/80 border border-amber-800 rounded-lg px-2 py-1">
      Not an emergency service. In an emergency, call <b>911</b> (or your local emergency number).
      Detections can be wrong. <a href="/terms" className="underline">Terms of Use</a>
    </div>
  );
}

// Renders TERMS_OF_USE.md. A tiny markdown subset (headings, bullets,
// bold), which is enough for our own file and avoids a dependency.
export function TermsPage() {
  const [text, setText] = useState("Loading…");
  useEffect(() => {
    api<string>("/api/public/terms").then(setText).catch(() => setText("Could not load the Terms of Use."));
  }, []);
  return (
    <div className="max-w-3xl mx-auto p-6 space-y-2">
      <a href="/" className="text-sky-400 text-sm">← Back to map</a>
      <TermsText text={text} />
    </div>
  );
}

export function TermsText({ text }: { text: string }) {
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {text.split("\n").map((line, i) => {
        const bold = (s: string) =>
          s.split(/(\*\*[^*]+\*\*)/).map((part, j) =>
            part.startsWith("**") ? <b key={j}>{part.slice(2, -2)}</b> : <span key={j}>{part}</span>,
          );
        if (line.startsWith("# ")) return <h1 key={i} className="text-2xl font-bold mt-4">{line.slice(2)}</h1>;
        if (line.startsWith("## ")) return <h2 key={i} className="text-lg font-semibold mt-4">{line.slice(3)}</h2>;
        if (line.startsWith("- ")) return <li key={i} className="ml-5 list-disc">{bold(line.slice(2))}</li>;
        if (!line.trim()) return null;
        return <p key={i}>{bold(line)}</p>;
      })}
    </div>
  );
}
