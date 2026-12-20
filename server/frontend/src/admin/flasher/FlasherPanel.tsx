// "Flash" tab of the admin console: flash an ESP32-S3 node from the browser.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Uses esptool-js (Espressif's Web Serial flasher, the library ESP Web Tools
// is built on) so the token is rotated only AFTER the right chip is
// connected. Order of steps, and why:
//   1. Pick a node (or create a kit) and check the server URL the node will use.
//   2. Connect over Web Serial and confirm it's an ESP32-S3 with >= 8 MB flash.
//   3. POST flash-bundle: this ROTATES the device token, so it happens last
//      before writing. If writing then fails, just flash again.
//   4. Build the "ntwcfg" NVS image in the browser (nvs.ts, layout.ts) and
//      write it together with the factory image, erasing the chip first.
// Web Serial needs Chrome or Edge on a desktop, and a secure page:
// https://..., or http://localhost on the server itself.
// Wi-Fi is NOT set here: the neighbour's phone sends it over Bluetooth.
import { useEffect, useRef, useState } from "react";
import { ESPLoader, Transport } from "esptool-js";
import { api } from "../../api";
import type { AdminNode } from "../AdminPage";
import { bundleToNvs, FACTORY_OFFSET, FlashBundle, MIN_FLASH_BYTES, NTWCFG_OFFSET } from "./layout";

interface FlasherInfo {
  server_url: string;
  server_url_problem: string | null;
  firmware: { version: string; url: string; sha256: string | null } | null;
}

type Phase = "idle" | "working" | "done" | "error";
const NEW_KIT = "__new__";

async function sha256Hex(data: Uint8Array): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", data as Uint8Array<ArrayBuffer>);
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function flashBytes(size: string | undefined): number {
  const m = /^(\d+)(KB|MB)/.exec(size ?? "");
  return m ? Number(m[1]) * (m[2] === "MB" ? 1 << 20 : 1 << 10) : 0;
}

/** A factory image starts with the ESP image magic byte and must reach past the app offset. */
function checkFactoryImage(img: Uint8Array): string | null {
  if (img[0] !== 0xe9) return "That file isn't an ESP32 factory image (it should be firmware-X.Y.Z-factory.bin).";
  if (img.length < 0x30000) return "That file is too small to be a factory image. Use firmware-X.Y.Z-factory.bin, not the OTA .bin.";
  return null;
}

export default function FlasherPanel({ nodes, preselect, reload }: { nodes: AdminNode[]; preselect: string | null; reload: () => void }) {
  const serialOk = typeof navigator !== "undefined" && "serial" in navigator && window.isSecureContext;
  const real = nodes.filter((n) => !n.simulated && n.origin === "local");
  const [info, setInfo] = useState<FlasherInfo | null>(null);
  const [nodeId, setNodeId] = useState<string>(preselect ?? NEW_KIT);
  const [url, setUrl] = useState("");
  const [localFile, setLocalFile] = useState<File | null>(null);
  const [useLocal, setUseLocal] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [step, setStep] = useState("");
  const [progress, setProgress] = useState(0);
  const [err, setErr] = useState("");
  const [tokenRotated, setTokenRotated] = useState(false);
  const [flashed, setFlashed] = useState<string | null>(null);
  const [log, setLog] = useState("");
  const logRef = useRef<HTMLPreElement>(null);

  useEffect(() => {
    api<FlasherInfo>("/api/admin/flasher").then((i) => {
      setInfo(i);
      setUrl(i.server_url);
      if (!i.firmware) setUseLocal(true);
    }).catch((e) => setErr((e as Error).message));
  }, []);
  useEffect(() => { if (preselect) setNodeId(preselect); }, [preselect]);
  useEffect(() => { logRef.current?.scrollTo(0, logRef.current.scrollHeight); }, [log]);

  const urlProblem = (() => {
    try {
      const u = new URL(url);
      if (!/^https?:$/.test(u.protocol)) return "Must start with http:// or https://";
      if (u.hostname === "localhost" || u.hostname.endsWith(".localhost") || /^127\.|^\[?::1\]?$|^0\.0\.0\.0$/.test(u.hostname))
        return "Nodes can't reach localhost. Use this server's LAN address (e.g. http://192.168.1.20:8000) or its public name.";
      return null;
    } catch {
      return "Not a valid URL.";
    }
  })();

  const terminal = {
    clean: () => setLog(""),
    write: (d: string) => setLog((l) => (l + d).slice(-20000)),
    writeLine: (d: string) => setLog((l) => (l + d + "\n").slice(-20000)),
  };

  async function loadFirmware(): Promise<Uint8Array> {
    if (useLocal) {
      if (!localFile) throw new Error("Choose a firmware-X.Y.Z-factory.bin file first.");
      return new Uint8Array(await localFile.arrayBuffer());
    }
    const fw = info!.firmware!;
    const res = await fetch(fw.url);
    if (!res.ok) throw new Error(`Couldn't download firmware ${fw.version} (${res.status}).`);
    const img = new Uint8Array(await res.arrayBuffer());
    if (fw.sha256 && (await sha256Hex(img)) !== fw.sha256) throw new Error("Firmware checksum mismatch: not flashing it.");
    return img;
  }

  async function run() {
    setErr(""); setPhase("working"); setProgress(0); setTokenRotated(false); setLog("");
    let transport: Transport | null = null;
    try {
      setStep("Loading firmware…");
      const factory = await loadFirmware();
      const bad = checkFactoryImage(factory);
      if (bad) throw new Error(bad);

      setStep("Choose the node's USB port in the browser dialog…");
      const port = await navigator.serial.requestPort();
      transport = new Transport(port, false);
      const loader = new ESPLoader({ transport, baudrate: 921600, romBaudrate: 115200, terminal });
      setStep("Connecting (hold BOOT and tap RESET if this hangs)…");
      await loader.main();
      if (loader.chip.CHIP_NAME !== "ESP32-S3") throw new Error(`This is an ${loader.chip.CHIP_NAME}. Nodes need an ESP32-S3.`);
      const size = flashBytes(await loader.detectFlashSize());
      if (size && size < MIN_FLASH_BYTES) throw new Error(`This board has ${size >> 20} MB of flash; nodes need at least 8 MB.`);

      let id = nodeId;
      if (id === NEW_KIT) {
        setStep("Creating a new kit…");
        const r = await api<{ kits: { id: string }[] }>("/api/admin/kits", { method: "POST", body: { count: 1, name_prefix: "Kit" } });
        id = r.kits[0].id;
        setNodeId(id);
        reload();
      }

      setStep("Issuing a new device token…");
      const bundle = await api<FlashBundle>(`/api/admin/nodes/${id}/flash-bundle`, { method: "POST", body: { server_url: url } });
      setTokenRotated(true);
      const nvs = bundleToNvs(bundle);

      setStep("Erasing and writing (about a minute)…");
      await loader.writeFlash({
        fileArray: [{ data: factory, address: FACTORY_OFFSET }, { data: nvs, address: NTWCFG_OFFSET }],
        flashMode: "keep", flashFreq: "keep", flashSize: "keep",
        eraseAll: true, compress: true,
        reportProgress: (i, written, total) => setProgress(i === 0 ? (written / total) * 0.97 : 0.97 + (written / total) * 0.03),
      });
      setStep("Restarting the node…");
      await loader.after("hard_reset");
      setProgress(1);
      setFlashed(id);
      setPhase("done");
      reload();
    } catch (e) {
      const msg = (e as Error).message || String(e);
      setErr(/No port selected/i.test(msg) ? "No port chosen." : msg);
      setPhase("error");
    } finally {
      await transport?.disconnect().catch(() => {});
    }
  }

  if (!serialOk) {
    return (
      <div className="text-sm space-y-2">
        <h3 className="font-semibold">Flash a node</h3>
        <p className="text-amber-300">
          This browser can't reach USB devices. Use <b>Chrome or Edge on a desktop</b>, and open this page over
          <b> https://</b> or at <b>http://localhost</b> on the server itself. Browsers only allow Web Serial on secure pages.
        </p>
      </div>
    );
  }

  const busy = phase === "working";
  const canFlash = !busy && !urlProblem && (useLocal ? !!localFile : !!info?.firmware);

  return (
    <div className="space-y-3 text-sm">
      <div className="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-3">
        <h3 className="font-semibold">Flash a node</h3>
        <p className="text-[11px] text-slate-400">
          Plug an ESP32-S3 into this computer over USB. This writes the firmware and the node's identity (id, device token,
          server address, Bluetooth, relay and VPN settings). Wi-Fi is set later from the app over Bluetooth.
        </p>

        <label className="block space-y-1">
          <span className="text-xs text-slate-400">Node</span>
          <select className="input" value={nodeId} disabled={busy} onChange={(e) => setNodeId(e.target.value)}>
            <option value={NEW_KIT}>➕ New kit (create one now)</option>
            {real.map((n) => (
              <option key={n.id} value={n.id}>{n.name} · {n.id}{n.claimed ? " · has owner" : ""}</option>
            ))}
          </select>
        </label>

        <label className="block space-y-1">
          <span className="text-xs text-slate-400">Server address the node will use</span>
          <input className="input font-mono text-xs" value={url} disabled={busy} onChange={(e) => setUrl(e.target.value.trim())} />
          {urlProblem && <span className="block text-[11px] text-amber-300">{urlProblem}</span>}
          {!urlProblem && <span className="block text-[11px] text-slate-500">Set PUBLIC_URL in .env to change the default.</span>}
        </label>

        <div className="space-y-1">
          <span className="text-xs text-slate-400">Firmware</span>
          {info?.firmware && (
            <label className="flex items-center gap-2">
              <input type="radio" checked={!useLocal} disabled={busy} onChange={() => setUseLocal(false)} />
              Version {info.firmware.version} from this server (checksum verified)
            </label>
          )}
          <label className="flex items-center gap-2">
            <input type="radio" checked={useLocal} disabled={busy} onChange={() => setUseLocal(true)} />
            A file on this computer
          </label>
          {useLocal && (
            <input type="file" accept=".bin" disabled={busy} className="text-xs"
              onChange={(e) => setLocalFile(e.target.files?.[0] ?? null)} />
          )}
          {!info?.firmware && (
            <p className="text-[11px] text-slate-500">
              No firmware published on this server yet. Use <code>firmware-X.Y.Z-factory.bin</code> from a GitHub Release or
              your own build (<code>firmware/</code>, see its README).
            </p>
          )}
        </div>

        {nodeId !== NEW_KIT && real.find((n) => n.id === nodeId)?.online && (
          <p className="text-[11px] text-amber-300">This node is online now. Flashing gives it a new token and erases its Wi-Fi, so its owner sets Wi-Fi again.</p>
        )}

        <button className="btn w-full" disabled={!canFlash} onClick={run}>
          {busy ? "Flashing…" : "Connect & flash"}
        </button>

        {busy && (
          <div className="space-y-1">
            <div className="text-xs text-slate-300">{step}</div>
            <div className="h-2 bg-slate-800 rounded"><div className="h-2 bg-sky-500 rounded" style={{ width: `${Math.round(progress * 100)}%` }} /></div>
          </div>
        )}
        {phase === "error" && (
          <div className="text-xs bg-rose-950 border border-rose-800 rounded p-2 space-y-1">
            <div>{err}</div>
            {tokenRotated && <div>The node's old token no longer works. Flash it again to finish.</div>}
          </div>
        )}
        {phase === "done" && flashed && (
          <div className="text-xs bg-emerald-950 border border-emerald-800 rounded p-2 space-y-1">
            <div><b>{flashed}</b> is flashed and restarting.</div>
            <div>Next: give it Wi-Fi from the app by scanning its sticker. It shows as online in Nodes after its first heartbeat.</div>
            <a className="underline" href={`/admin/stickers?ids=${flashed}`} target="_blank" rel="noreferrer">Print its sticker →</a>
          </div>
        )}
      </div>

      {log && (
        <details className="text-xs">
          <summary className="cursor-pointer text-slate-400">Flasher log</summary>
          <pre ref={logRef} className="mt-1 max-h-48 overflow-auto bg-black/60 p-2 rounded text-[10px] whitespace-pre-wrap">{log}</pre>
        </details>
      )}
    </div>
  );
}
