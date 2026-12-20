// Flash layout + the settings bundle the flasher writes.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// These offsets MUST match firmware/partitions.csv. If you change one, change
// both, and bump BUNDLE_VERSION if the firmware has to read keys differently.
//
//   0x000000  factory image (bootloader + partition table + otadata + app),
//             published by CI as firmware-X.Y.Z-factory.bin
//   0x012000  "ntwcfg" NVS partition: this node's identity and settings,
//             built in the browser (nvs.ts) right after the token is rotated
//
// The firmware reads "ntwcfg" read-only. Everything that changes later
// (newer config from heartbeats, Wi-Fi, the owner's Bluetooth password)
// lives in the normal "nvs" partition, so a Bluetooth "Reset" wipes that
// but the node keeps its identity.
//
// Wi-Fi credentials are NEVER part of this bundle: neighbours send them
// from the app to the node over Bluetooth (project rule 3).
import { buildNvsImage } from "./nvs";

export const FACTORY_OFFSET = 0x0;
export const NTWCFG_OFFSET = 0x12000;
export const NTWCFG_SIZE = 0x6000;
export const MIN_FLASH_BYTES = 8 * 1024 * 1024;
export const NVS_NAMESPACE = "ntw";
export const BUNDLE_VERSION = 1;

/** What POST /api/admin/nodes/{id}/flash-bundle returns (server/app/kits.py `flash_bundle`). */
export interface FlashBundle {
  node_id: string;
  auth_token: string;
  server_url: string;
  enabled_types: string[];
  ble: Record<string, unknown>;
  relay: Record<string, unknown>;
  vpn: Record<string, unknown>;
  sticker: { qr_text: string; code: string; ble_name: string; label: string };
}

/** The "ntwcfg" partition image for one node. */
export function bundleToNvs(b: FlashBundle, now = Math.floor(Date.now() / 1000)): Uint8Array {
  // Same shape as a heartbeat reply, so the firmware parses both with one function.
  const cfg = JSON.stringify({ enabled_types: b.enabled_types, ble: b.ble, relay: b.relay, vpn: b.vpn });
  return buildNvsImage(
    [{
      name: NVS_NAMESPACE,
      entries: {
        ver: { type: "u8", value: BUNDLE_VERSION },
        node_id: { type: "string", value: b.node_id },
        token: { type: "string", value: b.auth_token },
        server_url: { type: "string", value: b.server_url },
        cfg: { type: "string", value: cfg },
        flashed_at: { type: "u32", value: now },
      },
    }],
    NTWCFG_SIZE,
  );
}
