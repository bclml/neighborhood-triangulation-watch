// Siren detector. See siren.h for the idea.
#include "siren.h"

#include <math.h>
#include <string.h>

#include "fft.h"

#define TOTAL (NTW_SIREN_CTX + NTW_SIREN_WIN_FRAMES)
#define HYST_HZ 40.0f       // a turning point must be followed by this much pitch change
#define MAX_GAP 2           // tonal gaps of up to 2 frames (64 ms) are bridged

const char *ntw_siren_pattern_name(ntw_siren_pattern_t p)
{
    switch (p) {
    case NTW_SIREN_WAIL: return "wail";
    case NTW_SIREN_YELP: return "yelp";
    case NTW_SIREN_HILO: return "hilo";
    default: return "unknown";
    }
}

void ntw_siren_init(ntw_siren_t *d, float fs)
{
    memset(d, 0, sizeof(*d));
    d->fs = fs;
    d->f_lo = 450.0f;
    d->f_hi = 1900.0f;
    d->tonal_db = 12.0f;
    d->min_dbfs = -70.0f;
    d->min_sweep_hz = 100.0f;
    d->last_lm_t = INT64_MIN;
    for (int i = 0; i < NTW_SIREN_N; i++) d->hann[i] = 0.5f - 0.5f * cosf(6.2831853f * (float)i / NTW_SIREN_N);
}

static void analyse_frame(ntw_siren_t *d)
{
    const int N = NTW_SIREN_N;
    double e = 0;
    for (int i = 0; i < N; i++) {
        e += (double)d->in[i] * d->in[i];
        d->fft[2 * i] = d->in[i] * d->hann[i];
        d->fft[2 * i + 1] = 0;
    }
    ntw_fft(d->fft, N);
    const float bin_hz = d->fs / N;
    const int lo = (int)ceilf(d->f_lo / bin_hz), hi = (int)floorf(d->f_hi / bin_hz);
    float pk = 0;
    int pk_i = lo;
    double sum = 0;
    static float pw[NTW_SIREN_N / 2];
    for (int k = lo - 1; k <= hi + 1; k++) {
        pw[k] = d->fft[2 * k] * d->fft[2 * k] + d->fft[2 * k + 1] * d->fft[2 * k + 1];
    }
    for (int k = lo; k <= hi; k++) {
        sum += pw[k];
        if (pw[k] > pk) { pk = pw[k]; pk_i = k; }
    }
    // Band mean without the peak's own main lobe (+-2 bins).
    double rest = sum;
    int rest_n = hi - lo + 1;
    for (int k = pk_i - 2; k <= pk_i + 2; k++) {
        if (k >= lo && k <= hi) { rest -= pw[k]; rest_n--; }
    }
    const float mean_rest = rest_n > 0 ? (float)(rest / rest_n) : 1e-20f;
    const float level = e > 0 ? (float)(10.0 * log10(e / N)) : -200.0f;
    const float tonality = 10.0f * log10f((pk + 1e-20f) / (mean_rest + 1e-20f));

    // Parabolic interpolation on log power for a sub-bin pitch.
    const float a = logf(pw[pk_i - 1] + 1e-20f), b = logf(pw[pk_i] + 1e-20f), c = logf(pw[pk_i + 1] + 1e-20f);
    const float den = a - 2 * b + c;
    const float delta = fabsf(den) > 1e-9f ? 0.5f * (a - c) / den : 0.0f;

    const int idx = d->ctx + d->nf;
    d->pitch[idx] = ((float)pk_i + (delta > 0.5f ? 0.5f : delta < -0.5f ? -0.5f : delta)) * bin_hz;
    d->level[idx] = level;
    d->tonal[idx] = (tonality > d->tonal_db && level > d->min_dbfs) ? 1 : 0;
    d->ft[idx] = d->in_start + N / 2;
    d->nf++;
}

static int cmp_float(const void *a, const void *b)
{
    const float x = *(const float *)a, y = *(const float *)b;
    return (x > y) - (x < y);
}

// Small insertion sort: avoids pulling qsort into tight firmware loops.
static void sort_f(float *v, int n)
{
    for (int i = 1; i < n; i++) {
        float t = v[i];
        int j = i - 1;
        while (j >= 0 && cmp_float(&v[j], &t) > 0) { v[j + 1] = v[j]; j--; }
        v[j + 1] = t;
    }
}

static void add_landmark(ntw_siren_t *d, ntw_siren_event_t *ev, double t, float f, int peak)
{
    const int64_t ti = (int64_t)llround(t);
    if (ti <= d->last_lm_t) return;                         // already reported in the previous window
    if (ev->n_landmarks >= NTW_SIREN_MAX_LM) return;
    ev->lm[ev->n_landmarks++] = (ntw_siren_landmark_t){ .t = ti, .freq_hz = f, .peak = peak };
}

static int evaluate(ntw_siren_t *d, ntw_siren_event_t *ev)
{
    const int total = d->ctx + d->nf, w0 = d->ctx;
    int tonal_n = 0;
    float lvl = -200;
    for (int i = w0; i < total; i++) {
        tonal_n += d->tonal[i];
        if (d->level[i] > lvl) lvl = d->level[i];
    }
    const float frac = (float)tonal_n / (float)d->nf;
    if (frac < 0.5f) return 0;

    // Track with NaN gaps; bridge short gaps; 3-point median.
    float raw[TOTAL], tr[TOTAL];
    for (int i = 0; i < total; i++) raw[i] = d->tonal[i] ? d->pitch[i] : NAN;
    for (int i = 0; i < total; i++) {
        if (!isnan(raw[i])) continue;
        int j = i;
        while (j < total && isnan(raw[j])) j++;
        if (i > 0 && j < total && j - i <= MAX_GAP) {
            for (int k = i; k < j; k++) raw[k] = raw[i - 1] + (raw[j] - raw[i - 1]) * (float)(k - i + 1) / (float)(j - i + 1);
        }
        i = j;
    }
    for (int i = 0; i < total; i++) {
        if (isnan(raw[i]) || i == 0 || i == total - 1 || isnan(raw[i - 1]) || isnan(raw[i + 1])) { tr[i] = raw[i]; continue; }
        float m[3] = { raw[i - 1], raw[i], raw[i + 1] };
        sort_f(m, 3);
        tr[i] = m[1];
    }

    // Pitch range inside the window (5th..95th percentile) and continuity.
    float v[TOTAL];
    int nv = 0, smooth = 0, pairs = 0;
    for (int i = w0; i < total; i++) {
        if (isnan(tr[i])) continue;
        v[nv++] = tr[i];
        if (i > w0 && !isnan(tr[i - 1])) { pairs++; smooth += fabsf(tr[i] - tr[i - 1]) < 250.0f; }  // a fast yelp moves ~120 Hz per frame
    }
    if (nv < 4) return 0;
    sort_f(v, nv);
    const float f_lo5 = v[nv / 20], f_hi95 = v[nv - 1 - nv / 20];
    if (f_hi95 - f_lo5 < d->min_sweep_hz) return 0;            // steady tone: not a siren (horns: classifier hook)
    if (pairs && (float)smooth / pairs < 0.7f) return 0;    // pitch jumping around: speech-like/noise, not a siren

    memset(ev, 0, sizeof(*ev));
    ev->window_start = d->ft[w0] - NTW_SIREN_N / 2;
    ev->level_dbfs = lvl;
    ev->f_min = f_lo5;
    ev->f_max = f_hi95;
    ev->tonal_frac = frac;

    // Hi-lo: two steady levels.
    const float mid = 0.5f * (f_lo5 + f_hi95);
    double s[2] = { 0, 0 }, s2[2] = { 0, 0 };
    int cnt[2] = { 0, 0 };
    for (int i = 0; i < nv; i++) {
        const int h = v[i] >= mid;
        s[h] += v[i];
        s2[h] += (double)v[i] * v[i];
        cnt[h]++;
    }
    int hilo = 0;
    if (cnt[0] >= nv / 5 && cnt[1] >= nv / 5) {
        const double m0 = s[0] / cnt[0], m1 = s[1] / cnt[1];
        const double sd0 = sqrt(fmax(0.0, s2[0] / cnt[0] - m0 * m0)), sd1 = sqrt(fmax(0.0, s2[1] / cnt[1] - m1 * m1));
        hilo = sd0 < 35 && sd1 < 35 && m1 / m0 > 1.12 && m1 / m0 < 1.7;
    }

    if (hilo) {
        // Landmarks for hi-lo are the switches, timed where the pitch crosses the middle:
        // a switch down (end of the high tone) is a "peak", a switch up is a "trough".
        for (int i = 1; i < total; i++) {
            if (isnan(tr[i]) || isnan(tr[i - 1])) continue;
            const int up = tr[i - 1] < mid && tr[i] >= mid, down = tr[i - 1] >= mid && tr[i] < mid;
            if (!up && !down) continue;
            const double f = (mid - tr[i - 1]) / (tr[i] - tr[i - 1]);
            add_landmark(d, ev, (double)d->ft[i - 1] + f * (double)(d->ft[i] - d->ft[i - 1]), mid, down);
        }
        ev->pattern = NTW_SIREN_HILO;
    } else {
        // Turning points, zig-zag style: follow the pitch up (or down) and confirm the
        // extreme once it has moved HYST_HZ back the other way. The time is refined
        // with a parabola through the extreme and its neighbours.
        int dir = 0, hi = -1, lo = -1, ext = -1;
        for (int i = 0; i < total; i++) {
            if (isnan(tr[i])) { dir = 0; hi = lo = ext = -1; continue; }
            if (hi < 0) { hi = lo = i; continue; }
            if (dir == 0) {
                if (tr[i] > tr[hi]) hi = i;
                if (tr[i] < tr[lo]) lo = i;
                if (tr[hi] - tr[lo] >= HYST_HZ) { dir = hi > lo ? 1 : -1; ext = hi > lo ? hi : lo; }
                continue;
            }
            if ((dir == 1 && tr[i] >= tr[ext]) || (dir == -1 && tr[i] <= tr[ext])) { ext = i; continue; }
            if (fabsf(tr[i] - tr[ext]) < HYST_HZ) continue;
            double t = (double)d->ft[ext];
            if (ext > 0 && ext < total - 1 && !isnan(tr[ext - 1]) && !isnan(tr[ext + 1])) {
                const double a = tr[ext - 1], b = tr[ext], c = tr[ext + 1], den = a - 2 * b + c;
                if (fabs(den) > 1e-6) {
                    double off = 0.5 * (a - c) / den;
                    off = off > 0.5 ? 0.5 : off < -0.5 ? -0.5 : off;
                    t += off * NTW_SIREN_HOP;
                }
            }
            add_landmark(d, ev, t, tr[ext], dir == 1);
            dir = -dir;
            ext = i;
        }
        const float dur_s = (float)(d->nf * NTW_SIREN_HOP) / d->fs;
        if (ev->n_landmarks >= 2) {
            const float period = 2.0f * dur_s / (float)ev->n_landmarks;
            ev->pattern = period < 0.8f ? NTW_SIREN_YELP : NTW_SIREN_WAIL;
        } else {
            ev->pattern = NTW_SIREN_WAIL;                    // slow sweep: at most one turn in 2 s
        }
    }
    if (ev->n_landmarks) d->last_lm_t = ev->lm[ev->n_landmarks - 1].t;

    float conf = 0.4f + 0.5f * (frac - 0.5f) / 0.5f + ((f_hi95 - f_lo5) > 300.0f ? 0.1f : 0.0f);
    ev->confidence = conf > 0.95f ? 0.95f : conf;
    return 1;
}

int ntw_siren_process(ntw_siren_t *d, const float *x, size_t n, int64_t first_sample, ntw_siren_event_t *out)
{
    int found = 0;
    if (n && d->next != first_sample && (d->fill || d->nf || d->ctx)) {
        const ntw_siren_t cfg = *d;
        ntw_siren_init(d, cfg.fs);
        d->f_lo = cfg.f_lo; d->f_hi = cfg.f_hi; d->tonal_db = cfg.tonal_db;
        d->min_dbfs = cfg.min_dbfs; d->min_sweep_hz = cfg.min_sweep_hz;
    }
    if (!d->fill) d->in_start = first_sample;
    d->next = first_sample;
    for (size_t i = 0; i < n; i++) {
        d->in[d->fill++] = x[i];
        d->next++;
        if (d->fill < NTW_SIREN_N) continue;
        analyse_frame(d);
        memmove(d->in, d->in + NTW_SIREN_HOP, sizeof(float) * (NTW_SIREN_N - NTW_SIREN_HOP));
        d->fill = NTW_SIREN_N - NTW_SIREN_HOP;
        d->in_start += NTW_SIREN_HOP;
        if (d->nf < NTW_SIREN_WIN_FRAMES) continue;

        if (!found && evaluate(d, out)) found = 1;
        // Keep the last CTX frames as context for the next window.
        const int total = d->ctx + d->nf, from = total - NTW_SIREN_CTX;
        memmove(d->pitch, d->pitch + from, sizeof(float) * NTW_SIREN_CTX);
        memmove(d->level, d->level + from, sizeof(float) * NTW_SIREN_CTX);
        memmove(d->tonal, d->tonal + from, NTW_SIREN_CTX);
        memmove(d->ft, d->ft + from, sizeof(int64_t) * NTW_SIREN_CTX);
        d->ctx = NTW_SIREN_CTX;
        d->nf = 0;
    }
    return found;
}
