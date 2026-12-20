// GPS position and a microsecond UTC clock disciplined by the GPS PPS pulse.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Wiring (verified): NEO-6M/7M TX -> GPIO18 (UART1 RX), RX -> GPIO17, PPS -> GPIO7.
//
// How the clock works, conceptually:
//   * The local clock is esp_timer (microseconds since boot, crystal-based).
//   * PPS rises exactly at the start of each UTC second. The interrupt notes
//     the local time of every edge.
//   * The NMEA sentence ($GxRMC) that follows an edge says which UTC second
//     that edge was. Pairing them gives local time <-> UTC.
//   * Consecutive edges measure how fast the local crystal really runs (it
//     drifts by tens of ppm), so between edges local time is scaled to UTC.
//   * "pps_synced" means: fix + PPS within the last 2 s + at least 3 good
//     pulses in a row. Only then is a timestamp good enough for TDOA (the
//     server ignores unsynced nodes for TDOA and uses them for the heatmap).
//   * Without GPS the clock is set roughly from the server's time in
//     heartbeat replies (gps_clock_set_from_server), and the node reports
//     from its registered address.
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool fix;            // valid position fix
    double lat, lon;
    float hdop;
    int sats;
    bool pps_synced;
    bool utc_known;      // from PPS or (roughly) from the server
} ntw_gps_status_t;

void gps_clock_start(void);
void gps_clock_status(ntw_gps_status_t *out);

/** UTC microseconds for a local esp_timer time. 0 if UTC isn't known yet. */
int64_t gps_clock_utc_us(int64_t local_us);

/** Rough UTC from the server (heartbeat reply). Ignored while PPS-synced. */
void gps_clock_set_from_server(int64_t server_utc_us, int64_t local_us_at_receive);
