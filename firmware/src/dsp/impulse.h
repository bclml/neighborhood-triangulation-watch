// Impulse ("bang") detector: finds the onset of gunshots, fireworks,
// backfires, crashes and other sharp sounds, to the sample.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// How it works, conceptually:
//   * Audio is cut into 1 ms blocks. A slow running average of block power
//     is the "background" (about 0.5 s memory; it adapts faster when a loud
//     sound simply keeps going, like construction).
//   * A block that is TRIGGER_DB louder than the background, and above an
//     absolute floor, triggers.
//   * The ONSET is then found by looking back a few milliseconds for the
//     first sample above a threshold set from the background and the block's
//     peak. This happens before any clipping peak, so a clipped bang still
//     gets a precise onset. Onset precision is what TDOA needs: 1 sample at
//     48 kHz is ~21 µs, ~7 mm of sound travel.
//   * The next 50 ms are kept to measure simple features (peak, rise and
//     decay time, crest factor, spectral centroid, clipping) for the
//     classifier hook (classifier.h). Then the detector rests for 150 ms so
//     echoes of the same bang aren't reported again.
// Everything lives in RAM and is overwritten continuously. Nothing here
// records or sends audio (project rule 1).
//
// Pure C, no ESP-IDF: unit-tested on a PC in firmware/test/host.
#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define NTW_IMP_RING 512          // lookback ring (>= ~8 ms at 48 kHz), power of 2
#define NTW_IMP_CAPTURE_MAX 2400  // 50 ms at 48 kHz

typedef struct {
    int64_t onset_sample;  // global sample index of the onset
    float peak_dbfs;       // loudest sample, dB re full scale (0 = full scale)
    float snr_db;          // trigger block vs background
    float rise_ms;         // onset -> peak
    float decay_ms;        // peak -> 20 dB below the peak (capped at the capture length)
    float crest_db;        // peak vs RMS over the capture
    float centroid_hz;     // spectral centroid of the first ~21 ms
    int clipped;           // any sample at full scale
} ntw_impulse_event_t;

typedef struct {
    // Settings (ntw_impulse_init fills defaults; change before processing if needed).
    float fs;
    float trigger_db;      // block power over background, dB (default 15)
    float min_dbfs;        // block level floor, dBFS (default -65, ~55 dB SPL on an INMP441)
    float holdoff_ms;      // rest after an event (default 150)

    // State (private).
    int64_t n;
    int block, blk_cnt;
    double blk_acc;
    float blk_peak;
    double bg_pow;
    int warmup_blocks;
    int loud_blocks;
    float ring[NTW_IMP_RING];
    int capturing;
    int64_t cap_onset;
    int cap_len, cap_target;
    float snr_db;
    float cap[NTW_IMP_CAPTURE_MAX];
    int64_t holdoff_until;
} ntw_impulse_t;

void ntw_impulse_init(ntw_impulse_t *d, float fs);

/**
 * Feed samples (float, full scale = 1.0). `first_sample` is the global index
 * of x[0]; it must continue from the previous call (call ntw_impulse_init
 * again after a gap). Returns the number of events written to `out`.
 */
int ntw_impulse_process(ntw_impulse_t *d, const float *x, size_t n, int64_t first_sample,
                        ntw_impulse_event_t *out, int max_out);

#ifdef __cplusplus
}
#endif
