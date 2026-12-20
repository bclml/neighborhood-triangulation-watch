// Bluetooth setup: Wi-Fi from the neighbour's phone, plus owner controls.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Uses ESP-IDF's unified provisioning over BLE, so the official "ESP BLE
// Provisioning" app can also set Wi-Fi from the sticker's QR code (same
// name/pop keys). Our Android app does the same plus the "ntw-ctl" commands.
//
// Who may connect (rules come from the server's `ble` config):
//   * Pairing window: the first `window_s` seconds after power-on.
//       - window_mode "open":   no password (security 0). Physical presence
//                               (plugging the node in) is the credential.
//       - window_mode "master": security 1 with the password set to the
//                               HEX PBKDF2-SHA256 hash of the operator's
//                               master password. The node only knows that
//                               hash (from the server), never the password.
//                               The app reads the salt and iteration count
//                               from the provisioning "proto-ver" reply
//                               (capabilities "salt:<hex>", "iter:<n>") and
//                               derives the hash from the typed password.
//   * After the window: security 1 with the OWNER's password, which is the
//     sticker code until the owner changes it. It never leaves the node.
//   * Operator recovery with the master password = power-cycle the node and
//     connect inside the window. (Espressif's security 1 session accepts one
//     password at a time, so master and owner passwords can't both be live.)
//
// "ntw-ctl" endpoint (JSON in, JSON out, inside the encrypted session):
//   {"op":"status"}                        -> node id, firmware, Wi-Fi, GPS/PPS, counters
//   {"op":"set_password","password":"…"}  -> new owner password (8-20 chars), effective at once
//   {"op":"reset"}                         -> wipe Wi-Fi + owner password + runtime config, reboot
// Wi-Fi itself goes through the standard "prov-config" endpoint.
// Neither Wi-Fi nor Bluetooth passwords are ever sent to the server (project rule 3).
#pragma once

/** Start Bluetooth setup. Call after net_start() and settings_init(). */
void ble_setup_start(void);
