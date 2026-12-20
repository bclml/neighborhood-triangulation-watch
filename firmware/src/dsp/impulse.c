// Impulse detector. See impulse.h for the idea.
#include "impulse.h"

#include <math.h>
#include <string.h>

#include "fft.h"

#define RING_MASK (NTW_IMP_RING - 1)
#define LOOKBACK_MS 4.0f
#define CLIP_LEVEL 0.98f

static float db10(double p) { return p > 1e-20 ? (float)(10.0 * log10(p)) : -200.0f; }
static float db20(double a) { return a > 1e-10 ? (float)(20.0 * log10(a)) : -200.0f; }

void ntw_impulse_init(ntw_impulse_t *d, float fs)
{
    memset(d, 0, sizeof(*d));
    d->fs = fs;
    d->trigger_db = 15.0f;
    d->min_dbfs = -65.0f;
    d->holdoff_ms = 150.0f;
    d->block = (int)(fs / 1000.0f);          // 1 ms
    d->warmup_blocks = 200;                  // learn the background for 0.2 s first
    d->cap_target = (int)(fs * 0.05f);
    if (d->cap_target > NTW_IMP_CAPTURE_MAX) d->cap_target = NTW_IMP_CAPTURE_MAX;
}

static float spectral_centroid(const float *x, int len, float fs)
{
    static float buf[2 * 1024];
    const int n = len >= 1024 ? 1024 : (len >= 512 ? 512 : 0);
    if (!n) return 0.0f;
    for (int i = 0; i < n; i++) {
        const float w = 0.5f - 0.5f * cosf(6.2831853f * (float)i / (float)(n - 1));
        buf[2 * i] = x[i] * w;
        buf[2 * i + 1] = 0.0f;
    }
    ntw_fft(buf, (size_t)n);
    double num = 0, den = 0;
    for (int k = 1; k < n / 2; k++) {
        const double m = sqrt((double)buf[2 * k] * buf[2 * k] + (double)buf[2 * k + 1] * buf[2 * k + 1]);
        num += m * k * fs / n;
        den += m;
    }
    return den > 0 ? (float)(num / den) : 0.0f;
}

static void finish_capture(ntw_impulse_t *d, ntw_impulse_event_t *e)
{
    const float *c = d->cap;
    const int len = d->cap_len;
    int peak_i = 0, clipped = 0;
    float peak = 0;
    double sum2 = 0;
    for (int i = 0; i < len; i++) {
        const float a = fabsf(c[i]);
        if (a > peak) { peak = a; peak_i = i; }
        if (a >= CLIP_LEVEL) clipped = 1;
        sum2 += (double)c[i] * c[i];
    }
    // Decay: first 1 ms block after the peak whose RMS is 20 dB under the peak block's RMS.
    const int blk = d->block;
    double pk_blk = 0;
    for (int i = peak_i; i < peak_i + blk && i < len; i++) pk_blk += (double)c[i] * c[i];
    float decay_ms = 1000.0f * (float)(len - peak_i) / d->fs;
    for (int s = peak_i + blk; s + blk <= len; s += blk) {
        double p = 0;
        for (int i = s; i < s + blk; i++) p += (double)c[i] * c[i];
        if (p < pk_blk * 0.01) {
            decay_ms = 1000.0f * (float)(s - peak_i) / d->fs;
            break;
        }
    }
    e->onset_sample = d->cap_onset;
    e->peak_dbfs = db20(peak);
    e->snr_db = d->snr_db;
    e->rise_ms = 1000.0f * (float)peak_i / d->fs;
    e->decay_ms = decay_ms;
    e->crest_db = db20(peak) - db10(sum2 / (len ? len : 1));
    e->centroid_hz = spectral_centroid(c, len, d->fs);
    e->clipped = clipped;
}

int ntw_impulse_process(ntw_impulse_t *d, const float *x, size_t n, int64_t first_sample,
                        ntw_impulse_event_t *out, int max_out)
{
    int nout = 0;
    if (n && first_sample != d->n && d->n != 0) {
        // Gap in the stream: start over rather than mix unrelated audio.
        const ntw_impulse_t cfg = *d;
        ntw_impulse_init(d, cfg.fs);
        d->trigger_db = cfg.trigger_db;
        d->min_dbfs = cfg.min_dbfs;
        d->holdoff_ms = cfg.holdoff_ms;
    }
    d->n = first_sample;
    const float alpha_slow = 1.0f / 500.0f;  // ~0.5 s with 1 ms blocks
    const float alpha_fast = 1.0f / 40.0f;
    const int64_t holdoff = (int64_t)(d->holdoff_ms * d->fs / 1000.0f);
    const int lookback = (int)(LOOKBACK_MS * d->fs / 1000.0f);

    for (size_t i = 0; i < n; i++, d->n++) {
        const float s = x[i];
        d->ring[d->n & RING_MASK] = s;

        if (d->capturing) {
            d->cap[d->cap_len++] = s;
            if (d->cap_len >= d->cap_target) {
                if (nout < max_out) finish_capture(d, &out[nout++]);
                d->capturing = 0;
                d->holdoff_until = d->cap_onset + holdoff;
                d->blk_acc = 0;
                d->blk_cnt = 0;
                d->blk_peak = 0;
            }
            continue;
        }

        d->blk_acc += (double)s * s;
        if (fabsf(s) > d->blk_peak) d->blk_peak = fabsf(s);
        if (++d->blk_cnt < d->block) continue;

        // ---- one 1 ms block done ----
        const double p = d->blk_acc / d->blk_cnt;
        const float blk_peak = d->blk_peak;
        d->blk_acc = 0;
        d->blk_cnt = 0;
        d->blk_peak = 0;

        if (d->warmup_blocks > 0) {
            d->bg_pow = d->bg_pow == 0 ? p : d->bg_pow + (p - d->bg_pow) * 0.05;
            d->warmup_blocks--;
            continue;
        }
        const float over = db10(p) - db10(d->bg_pow);
        const int resting = d->n < d->holdoff_until;
        if (!resting && over > d->trigger_db && db10(p) > d->min_dbfs) {
            // Trigger. Find the onset in the lookback: first sample over the threshold.
            const float thr = fmaxf(4.0f * sqrtf((float)d->bg_pow), 0.15f * blk_peak);
            const int64_t end = d->n + 1;              // one past the newest sample
            int64_t start = end - d->block - lookback;
            if (start < end - NTW_IMP_RING + 1) start = end - NTW_IMP_RING + 1;
            int64_t onset = end - 1;
            for (int64_t k = start; k < end; k++) {
                if (fabsf(d->ring[k & RING_MASK]) > thr) { onset = k; break; }
            }
            d->capturing = 1;
            d->cap_onset = onset;
            d->snr_db = over;
            d->cap_len = 0;
            for (int64_t k = onset; k < end && d->cap_len < d->cap_target; k++) d->cap[d->cap_len++] = d->ring[k & RING_MASK];
            d->loud_blocks = 0;
            continue;
        }
        // Background: slow normally; faster if the level has stayed high for 300 ms (a sustained noise).
        d->loud_blocks = over > 6.0f ? d->loud_blocks + 1 : 0;
        const float a = d->loud_blocks > 300 ? alpha_fast : alpha_slow;
        d->bg_pow += (p - d->bg_pow) * a;
    }
    return nout;
}
