// NVS partition image generator (runs in the browser).
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// The flasher writes each node's settings (node id, device token, server URL,
// Bluetooth/relay/VPN config) as a ready-made ESP-IDF NVS partition, flashed
// in the same pass as the firmware. The firmware then reads it with the
// normal `nvs_open_from_partition()` API, so there is no serial handshake.
//
// This file reproduces Espressif's `nvs_partition_gen.py` (format version 2,
// no encryption) byte for byte. `nvs.test.ts` checks that against a golden
// image made by the official tool; regenerate it as that test describes if
// you change anything here.
//
// Format in one paragraph: the partition is a row of 4096-byte pages. A page
// starts with a 32-byte header (state, sequence number, version, CRC), then a
// 32-byte bitmap (2 bits per entry), then 126 entries of 32 bytes. Each entry
// has a namespace index, a type, a span (how many entries it uses), a CRC and
// a 16-byte key, followed by 8 bytes of data. Strings put their length and
// data CRC in those 8 bytes and the text in the next entries. The first entry
// of a namespace maps its name to an index. Unused flash stays 0xFF.
//
// Only what the flasher needs is supported: u8/u32 numbers and strings.

export const PAGE_SIZE = 4096;
const ENTRY_SIZE = 32;
const FIRST_ENTRY_OFFSET = 64;
const MAX_ENTRIES = 126;
const MAX_STRING_BYTES = 4000; // v2 limit, including the terminating NUL

const STATE_ACTIVE = 0xfffffffe;
const STATE_FULL = 0xfffffffc;
const VERSION2 = 0xfe;
const CHUNK_ANY = 0xff;

const TYPE_U8 = 0x01;
const TYPE_U32 = 0x04;
const TYPE_SZ = 0x21;

export type NvsValue =
  | { type: "u8"; value: number }
  | { type: "u32"; value: number }
  | { type: "string"; value: string };

export interface NvsNamespace {
  name: string;
  entries: Record<string, NvsValue>;
}

// --- CRC32 exactly like Python's zlib.crc32(data, 0xFFFFFFFF) --------------
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(data: Uint8Array, seed = 0xffffffff): number {
  let c = ~seed >>> 0;
  for (let i = 0; i < data.length; i++) c = CRC_TABLE[(c ^ data[i]) & 0xff] ^ (c >>> 8);
  return ~c >>> 0;
}

class Page {
  buf = new Uint8Array(PAGE_SIZE).fill(0xff);
  entryNum = 0;
  private view = new DataView(this.buf.buffer);

  constructor(seq: number) {
    const h = this.buf;
    this.view.setUint32(0, STATE_ACTIVE, true);
    this.view.setUint32(4, seq, true);
    h[8] = VERSION2;
    this.view.setUint32(28, crc32(h.subarray(4, 28)), true);
  }

  markFull() {
    this.view.setUint32(0, STATE_FULL, true);
  }

  fits(entries: number) {
    return this.entryNum + entries < MAX_ENTRIES;
  }

  write(data: Uint8Array, entries: number) {
    this.buf.set(data, FIRST_ENTRY_OFFSET + ENTRY_SIZE * this.entryNum);
    for (let i = 0; i < entries; i++) {
      const bit = this.entryNum * 2; // state 0b10 = "written"
      this.buf[32 + (bit >> 3)] &= ~(1 << (bit & 7));
      this.entryNum++;
    }
  }
}

function header(ns: number, type: number, span: number, key: string): Uint8Array {
  if (!/^[\x20-\x7e]{1,15}$/.test(key)) throw new Error(`NVS key "${key}" must be 1-15 ASCII characters`);
  const e = new Uint8Array(ENTRY_SIZE).fill(0xff);
  e[0] = ns;
  e[1] = type;
  e[2] = span;
  e[3] = CHUNK_ANY;
  e.fill(0, 8, 24);
  e.set(new TextEncoder().encode(key), 8);
  return e;
}

function sealHeader(e: Uint8Array) {
  const c = new Uint8Array(28);
  c.set(e.subarray(0, 4), 0);
  c.set(e.subarray(8, 32), 4);
  new DataView(e.buffer).setUint32(4, crc32(c), true);
}

/** Build a complete NVS partition image of `size` bytes (a multiple of 4096, at least 3 pages). */
export function buildNvsImage(namespaces: NvsNamespace[], size: number): Uint8Array {
  if (size % PAGE_SIZE || size < 3 * PAGE_SIZE) throw new Error("NVS size must be a multiple of 4096 and at least 12 KiB");
  const pages: Page[] = [new Page(0)];
  const cur = () => pages[pages.length - 1];
  const place = (entries: number) => {
    if (!cur().fits(entries)) {
      cur().markFull();
      pages.push(new Page(pages.length));
    }
    // One page always stays free for NVS garbage collection.
    if (pages.length * PAGE_SIZE > size - PAGE_SIZE) throw new Error("Settings don't fit in the NVS partition");
    return cur();
  };

  namespaces.forEach((ns, i) => {
    const idx = i + 1;
    const nsEntry = header(0, TYPE_U8, 1, ns.name);
    nsEntry[24] = idx;
    sealHeader(nsEntry);
    place(1).write(nsEntry, 1);

    for (const [key, v] of Object.entries(ns.entries)) {
      if (v.type === "string") {
        const data = new TextEncoder().encode(v.value + "\0");
        if (data.length > MAX_STRING_BYTES) throw new Error(`NVS string "${key}" is too long (${data.length} bytes)`);
        const dataEntries = Math.ceil(data.length / ENTRY_SIZE);
        const e = header(idx, TYPE_SZ, dataEntries + 1, key);
        const dv = new DataView(e.buffer);
        dv.setUint16(24, data.length, true);
        dv.setUint32(28, crc32(data), true);
        sealHeader(e);
        const page = place(dataEntries + 1);
        page.write(e, 1);
        page.write(data, dataEntries);
      } else {
        const e = header(idx, v.type === "u8" ? TYPE_U8 : TYPE_U32, 1, key);
        const dv = new DataView(e.buffer);
        if (!Number.isInteger(v.value) || v.value < 0) throw new Error(`NVS number "${key}" must be a non-negative integer`);
        if (v.type === "u8") dv.setUint8(24, v.value);
        else dv.setUint32(24, v.value, true);
        sealHeader(e);
        place(1).write(e, 1);
      }
    }
  });

  const out = new Uint8Array(size).fill(0xff);
  pages.forEach((p, i) => out.set(p.buf, i * PAGE_SIZE));
  return out;
}
