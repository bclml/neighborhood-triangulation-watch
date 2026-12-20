// Siren detector: pitch tracking over 2 s windows, with pitch landmarks for TDOA.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Conceptually:
//   * Input is audio decimated to 8 kHz. Every 32 ms a 64 ms Hann-windowed
//     frame is FFT'd. The strongest peak between 450 and 1900 Hz is the
//     frame's pitch (refined between FFT bins), and the frame counts as
//     "tonal" if that peak stands TONAL_DB above the rest of the band.
//   * Every ~2 s the window is judged. A siren is mostly tonal AND its pitch
//     sweeps (a steady tone, like most horns, is rejected here and left to the
//     classifier hook). The sweep shape gives the pattern: two steady levels
//     = hi-lo, fast up/down = yelp, slow up/down = wail.
//   * LANDMARKS are the turning points of the pitch track (peaks and
//     troughs) with their times. Every node hears the same turning point at
//     a different time, so the server can run TDOA on landmarks even though a
//     siren has no sharp onset (see wiki "Siren and Vehicle Tracking").
//   * Turning points are found with 8 frames of context from the previous
//     window, so one that falls on a window edge isn't lost.
// Only pitch numbers and times leave this file. Nothing here records or
// sends audio (project rule 1).
//
// Pure C, no ESP-IDF: unit-tested on a PC in firmware/test/host.
#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define NTW_SIREN_N 512             // FFT frame (64 ms at 8 kHz)
#define NTW_SIREN_HOP 256           // 32 ms
#define NTW_SIREN_WIN_FRAMES 62     // ~2 s per report
#define NTW_SIREN_CTX 8             // frames of context kept from the previous window
#define NTW_SIREN_MAX_LM 64

typedef enum { NTW_SIREN_UNKNOWN = 0, NTW_SIREN_WAIL, NTW_SIREN_YELP, NTW_SIREN_HILO } ntw_siren_pattern_t;

typedef struct {
    int64_t t;       // sample index (input rate) of the frame centre
    float freq_hz;
    int peak;        // 1 = peak (pitch high point), 0 = trough
} ntw_siren_landmark_t;

typedef struct {
    int64_t window_start;   // sample index (input rate) where the window starts
    float confidence;       // 0..1
    float level_dbfs;       // loudest frame in the window
    float f_min, f_max;     // pitch range seen
    float tonal_frac;
    ntw_siren_pattern_t pattern;
    int n_landmarks;
    ntw_siren_landmark_t lm[NTW_SIREN_MAX_LM];
} ntw_siren_event_t;

typedef struct {
    // Settings (ntw_siren_init fills defaults).
    float fs;           // input rate, normally 8000
    float f_lo, f_hi;   // pitch search band (450..1900 Hz)
    float tonal_db;     // peak over band mean (12 dB)
    float min_dbfs;     // frame level floor (-70 dBFS)
    float min_sweep_hz; // pitch range for a siren (100 Hz)

    // State (private).
    float in[NTW_SIREN_N];
    int fill;
    int64_t next;              // sample index of the next input sample
    int64_t in_start;          // sample index of in[0]
    int nf;                    // frames in the current window (after the context)
    int64_t win_start;
    float pitch[NTW_SIREN_CTX + NTW_SIREN_WIN_FRAMES];
    float level[NTW_SIREN_CTX + NTW_SIREN_WIN_FRAMES];
    unsigned char tonal[NTW_SIREN_CTX + NTW_SIREN_WIN_FRAMES];
    int64_t ft[NTW_SIREN_CTX + NTW_SIREN_WIN_FRAMES];
    int ctx;                   // context frames currently at the front
    float hann[NTW_SIREN_N];
    float fft[2 * NTW_SIREN_N];
    int64_t last_lm_t;
} ntw_siren_t;

void ntw_siren_init(ntw_siren_t *d, float fs);

/**
 * Feed samples (full scale = 1.0) starting at global sample index `first_sample`
 * (input rate). Returns 1 and fills `out` when a ~2 s window ends and holds a
 * siren, else 0. A gap in sample indices resets the detector.
 */
int ntw_siren_process(ntw_siren_t *d, const float *x, size_t n, int64_t first_sample, ntw_siren_event_t *out);

const char *ntw_siren_pattern_name(ntw_siren_pattern_t p);

#ifdef __cplusplus
}
#endif
