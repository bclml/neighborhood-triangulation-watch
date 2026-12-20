// Host (PC) tests for the detectors in firmware/src/dsp.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Run with `python firmware/test/host/run.py` (uses $CC, gcc, clang or zig).
// Signals are synthetic and deterministic (fixed-seed noise), so a failure is
// a real behaviour change. What matters most for TDOA is checked directly:
// the SAME bang heard with a delay must give onsets that differ by that delay,
// and siren turning points must be timed within a frame or so.
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../../src/dsp/impulse.h"
#include "../../src/dsp/siren.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static int failures = 0, checks = 0;
#define CHECK(cond, ...) do { checks++; if (!(cond)) { failures++; printf("  FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

// ---------------------------------------------------------------- signals
static unsigned int rng = 1;
static float uni(void) { rng = rng * 1664525u + 1013904223u; return (float)((rng >> 8) & 0xFFFFFF) / 16777216.0f; }
static float gauss(void) { float s = 0; for (int i = 0; i < 6; i++) s += uni(); return (s - 3.0f) / 0.7071f; }
static void noise(float *x, int n, float rms, unsigned int seed) { rng = seed; for (int i = 0; i < n; i++) x[i] = rms * gauss(); }

// A bang: sharp-onset decaying noise burst (deterministic shape for a given seed).
static void add_bang(float *x, int n, int at, float amp, float tau_s, float fs, unsigned int seed, int clip)
{
    unsigned int saved = rng;
    rng = seed;
    for (int i = at; i < n; i++) {
        const float t = (float)(i - at) / fs;
        float v = x[i] + amp * expf(-t / tau_s) * gauss();
        if (clip) v = v > 1 ? 1 : v < -1 ? -1 : v;
        x[i] = v;
    }
    rng = saved;
}

// ---------------------------------------------------------------- impulse
static int run_impulse(const float *x, int n, ntw_impulse_event_t *ev, int max)
{
    static ntw_impulse_t d;
    ntw_impulse_init(&d, 48000);
    int k = 0;
    for (int i = 0; i < n; i += 240) {                    // 5 ms chunks, like the I2S driver
        const int len = i + 240 <= n ? 240 : n - i;
        k += ntw_impulse_process(&d, x + i, (size_t)len, i, ev + k, max - k);
    }
    return k;
}

static void test_impulse(void)
{
    const float fs = 48000;
    const int n = 3 * 48000;
    float *a = malloc(sizeof(float) * n), *b = malloc(sizeof(float) * n);
    ntw_impulse_event_t ev[16];

    printf("impulse: quiet street\n");
    noise(a, n, 0.001f, 11);
    CHECK(run_impulse(a, n, ev, 16) == 0, "no events in background noise");

    printf("impulse: one bang, onset precision\n");
    noise(a, n, 0.001f, 12);
    add_bang(a, n, 60000, 0.15f, 0.006f, fs, 99, 0);
    int k = run_impulse(a, n, ev, 16);
    CHECK(k == 1, "one event, got %d", k);
    if (k >= 1) {
        CHECK(llabs(ev[0].onset_sample - 60000) <= 4, "onset %lld vs 60000", (long long)ev[0].onset_sample);
        CHECK(ev[0].snr_db > 30, "snr %.1f", ev[0].snr_db);
        CHECK(!ev[0].clipped, "not clipped");
    }

    printf("impulse: same bang 1234 samples later at another node (TDOA)\n");
    noise(b, n, 0.0015f, 13);                             // different background
    add_bang(b, n, 61234, 0.08f, 0.006f, fs, 99, 0);      // quieter: farther away
    ntw_impulse_event_t ev2[16];
    int k2 = run_impulse(b, n, ev2, 16);
    CHECK(k2 == 1, "one event, got %d", k2);
    if (k >= 1 && k2 >= 1) {
        const long long dd = (long long)(ev2[0].onset_sample - ev[0].onset_sample);
        CHECK(llabs(dd - 1234) <= 3, "onset difference %lld vs 1234 (+-3 samples = +-63 us)", dd);
    }

    printf("impulse: clipped bang keeps a precise onset\n");
    noise(a, n, 0.001f, 14);
    add_bang(a, n, 30000, 4.0f, 0.004f, fs, 98, 1);
    k = run_impulse(a, n, ev, 16);
    CHECK(k == 1, "one event, got %d", k);
    if (k >= 1) {
        CHECK(ev[0].clipped, "flagged clipped");
        CHECK(llabs(ev[0].onset_sample - 30000) <= 2, "onset %lld vs 30000", (long long)ev[0].onset_sample);
    }

    printf("impulse: bang + echo 60 ms later is one event; two bangs 1 s apart are two\n");
    noise(a, n, 0.001f, 15);
    add_bang(a, n, 20000, 0.4f, 0.005f, fs, 97, 0);
    add_bang(a, n, 20000 + 2880, 0.15f, 0.005f, fs, 96, 0);
    add_bang(a, n, 20000 + 48000, 0.4f, 0.005f, fs, 95, 0);
    k = run_impulse(a, n, ev, 16);
    CHECK(k == 2, "two events, got %d", k);

    printf("impulse: sustained loud noise (construction) doesn't fire repeatedly\n");
    noise(a, n, 0.001f, 16);
    for (int i = 24000; i < n; i++) a[i] += 0.05f * gauss();
    k = run_impulse(a, n, ev, 16);
    CHECK(k <= 3, "at most a few events, got %d", k);

    free(a);
    free(b);
}

// ---------------------------------------------------------------- siren
typedef struct { int windows, detections, n_lm; ntw_siren_pattern_t last_pattern; ntw_siren_landmark_t lm[256]; } siren_run_t;

static void run_siren(const float *x, int n, siren_run_t *r)
{
    static ntw_siren_t d;
    static ntw_siren_event_t ev;
    memset(r, 0, sizeof(*r));
    ntw_siren_init(&d, 8000);
    for (int i = 0; i < n; i += 400) {
        const int len = i + 400 <= n ? 400 : n - i;
        if (ntw_siren_process(&d, x + i, (size_t)len, i, &ev)) {
            r->detections++;
            r->last_pattern = ev.pattern;
            for (int j = 0; j < ev.n_landmarks && r->n_lm < 256; j++) r->lm[r->n_lm++] = ev.lm[j];
        }
    }
    r->windows = n / (NTW_SIREN_WIN_FRAMES * NTW_SIREN_HOP);
}

// Tone following f(t), plus background noise.
static void synth(float *x, int n, float fs, float (*f)(float), float amp, float noise_rms, unsigned int seed)
{
    noise(x, n, noise_rms, seed);
    double ph = 0;
    for (int i = 0; i < n; i++) {
        ph += 2 * M_PI * f((float)i / fs) / fs;
        x[i] += amp * (float)sin(ph);
    }
}

static float f_wail(float t) { return 1050.0f + 450.0f * sinf(2 * (float)M_PI * t / 4.0f); }
static float f_yelp(float t) { float p = fmodf(t, 0.32f) / 0.32f; return 800.0f + 600.0f * (p < 0.5f ? 2 * p : 2 - 2 * p); }
static float f_hilo(float t) { return fmodf(t, 1.0f) < 0.5f ? 960.0f : 770.0f; }
static float f_steady(float t) { (void)t; return 1000.0f; }

static int near_landmark(const siren_run_t *r, double t_s, int peak, double tol_s)
{
    for (int i = 0; i < r->n_lm; i++)
        if (r->lm[i].peak == peak && fabs((double)r->lm[i].t / 8000.0 - t_s) <= tol_s) return 1;
    return 0;
}

static void test_siren(void)
{
    const float fs = 8000;
    const int n = 10 * 8000;
    float *x = malloc(sizeof(float) * n);
    siren_run_t r;

    printf("siren: wail (4 s sweep 600..1500 Hz)\n");
    synth(x, n, fs, f_wail, 0.05f, 0.002f, 21);
    run_siren(x, n, &r);
    CHECK(r.detections >= r.windows - 1, "detected in %d of %d windows", r.detections, r.windows);
    CHECK(r.last_pattern == NTW_SIREN_WAIL, "pattern %s", ntw_siren_pattern_name(r.last_pattern));
    // Peaks of sin at t = 1, 5, 9 s; troughs at 3, 7 s.
    CHECK(near_landmark(&r, 5.0, 1, 0.06), "peak near 5 s");
    CHECK(near_landmark(&r, 3.0, 0, 0.06), "trough near 3 s");
    CHECK(near_landmark(&r, 7.0, 0, 0.06), "trough near 7 s");
    for (int i = 1; i < r.n_lm; i++) CHECK(r.lm[i].t > r.lm[i - 1].t, "landmarks in order, no duplicates");

    printf("siren: yelp (0.32 s period)\n");
    synth(x, n, fs, f_yelp, 0.05f, 0.002f, 22);
    run_siren(x, n, &r);
    CHECK(r.detections >= r.windows - 1, "detected in %d of %d windows", r.detections, r.windows);
    CHECK(r.last_pattern == NTW_SIREN_YELP, "pattern %s", ntw_siren_pattern_name(r.last_pattern));
    CHECK(r.n_lm >= 40, "many landmarks (%d)", r.n_lm);

    printf("siren: hi-lo (960/770 Hz, 0.5 s each)\n");
    synth(x, n, fs, f_hilo, 0.05f, 0.002f, 23);
    run_siren(x, n, &r);
    CHECK(r.detections >= r.windows - 1, "detected in %d of %d windows", r.detections, r.windows);
    CHECK(r.last_pattern == NTW_SIREN_HILO, "pattern %s", ntw_siren_pattern_name(r.last_pattern));
    CHECK(near_landmark(&r, 4.5, 1, 0.04), "switch down near 4.5 s");
    CHECK(near_landmark(&r, 6.0, 0, 0.04), "switch up near 6.0 s");

    printf("siren: steady 1 kHz tone and plain noise are not sirens\n");
    synth(x, n, fs, f_steady, 0.05f, 0.002f, 24);
    run_siren(x, n, &r);
    CHECK(r.detections == 0, "steady tone: %d detections", r.detections);
    noise(x, n, 0.01f, 25);
    run_siren(x, n, &r);
    CHECK(r.detections == 0, "noise: %d detections", r.detections);

    printf("siren: faint siren under loud noise is not claimed\n");
    synth(x, n, fs, f_wail, 0.002f, 0.02f, 26);
    run_siren(x, n, &r);
    CHECK(r.detections == 0, "buried siren: %d detections", r.detections);
    free(x);
}

int main(void)
{
    test_impulse();
    test_siren();
    printf("\n%d checks, %d failed\n", checks, failures);
    return failures ? 1 : 0;
}
