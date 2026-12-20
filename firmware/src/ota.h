// Over-the-air updates from the node's own server.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
//   * Every 24 h (first check 2 min after boot) ask GET /api/firmware/latest.
//     The server only offers files it already checked against the release's
//     SHA-256 (server/app/updater.py), and the node checks AGAIN while
//     downloading, before switching to the new app.
//   * The new app goes into the idle OTA slot. After a reboot it is
//     "pending verify": if it crashes or reboots before confirming itself,
//     the bootloader goes back to the old app (CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE).
//   * It confirms itself after its first good heartbeat, or after 10 minutes
//     of running without one (a node whose Wi-Fi is down must not roll back
//     a good update just because it's offline).
#pragma once

void ota_start(void);
/** Called by uplink.c after each successful heartbeat. */
void ota_heartbeat_ok(void);
