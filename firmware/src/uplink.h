// Talking to the server: detections and the 60 s heartbeat.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Implements docs/wiki/Node-Telemetry-Protocol.md exactly (the server's
// DetectionIn / HeartbeatIn in server/app/api.py are the source of truth).
//   * Detections are queued by the audio task and sent by the uplink task,
//     so a slow network never stalls audio. If the queue is full the OLDEST
//     waiting detection is dropped (a stale bang is worth less than a new one).
//   * Every heartbeat reply carries the config (sound types, Bluetooth, relay,
//     VPN); it goes straight to settings_apply_json().
//   * The reply's server_time_us sets a rough clock when there's no GPS.
//   * Only numbers are sent. Never add audio or spectra here (project rule 1).
#pragma once
#include <stdbool.h>
#include <stdint.h>

#include "catalog.h"

#define NTW_MAX_LANDMARKS 64

typedef struct {
    ntw_type_t type;
    float confidence;            // 0..1
    float peak_db;               // dB SPL (approx.)
    int64_t onset_utc_us;        // bangs: onset; continuous sounds: start of the 2 s window
    const char *siren_pattern;   // sirens only (static string), else NULL
    int n_landmarks;
    struct { int64_t t_us; float freq_hz; bool peak; } lm[NTW_MAX_LANDMARKS];
} ntw_detection_t;

void uplink_start(void);
/** Queue a detection (copied). Never blocks. Drops it if the type isn't enabled. */
void uplink_send(const ntw_detection_t *d);
/** Counters for the Bluetooth status screen. */
void uplink_stats(uint32_t *sent, uint32_t *dropped, int64_t *last_heartbeat_ok_us);
