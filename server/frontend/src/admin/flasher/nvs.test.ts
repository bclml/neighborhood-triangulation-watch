// Checks nvs.ts against an image made by Espressif's own nvs_partition_gen
// (see __fixtures__/make_golden.py). Byte-identical or it fails.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { buildNvsImage, crc32, NvsNamespace, NvsValue } from "./nvs";

const dir = new URL("./__fixtures__/", import.meta.url);
const spec = JSON.parse(readFileSync(new URL("golden.json", dir), "utf8")) as {
  size: number;
  namespaces: { name: string; entries: [string, "u8" | "u32" | "string", string | number][] }[];
};
const golden = new Uint8Array(readFileSync(new URL("golden.bin", dir)));

describe("NVS image", () => {
  it("crc32 matches zlib.crc32(data, 0xFFFFFFFF)", () => {
    // zlib.crc32(b"123456789", 0xFFFFFFFF) == 0xd202d277
    expect(crc32(new TextEncoder().encode("123456789"))).toBe(0xd202d277);
  });

  it("is byte-identical to Espressif's nvs_partition_gen", () => {
    const namespaces: NvsNamespace[] = spec.namespaces.map((ns) => ({
      name: ns.name,
      entries: Object.fromEntries(ns.entries.map(([k, type, value]) => [k, { type, value } as NvsValue])),
    }));
    const img = buildNvsImage(namespaces, spec.size);
    expect(img.length).toBe(golden.length);
    const firstDiff = img.findIndex((b, i) => b !== golden[i]);
    expect(firstDiff).toBe(-1);
  });

  it("refuses settings that don't fit", () => {
    const big = Object.fromEntries(Array.from({ length: 12 }, (_, i) => [`k${i}`, { type: "string", value: "z".repeat(3000) } as NvsValue]));
    expect(() => buildNvsImage([{ name: "ntw", entries: big }], 0x6000)).toThrow(/fit/);
  });
});
