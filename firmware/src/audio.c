// Microphone + detectors. See audio.h.
#include "audio.h"

#include <math.h>
#include <string.h>

#include "classifier.h"
#include "driver/i2s_std.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "gps_clock.h"
#include "impulse.h"
#include "siren.h"
#include "uplink.h"

static const char *TAG = "audio";

#define FS 48000
#define FRAMES 240                 // samples per DMA buffer (5 ms)
#define DESC 8                     // DMA buffers
#define DECIM 6                    // 48 kHz -> 8 kHz
#define FIR_TAPS 48
#define TS_RING 32
#define SPL_OFFSET 120.0f          // INMP441: dB SPL ~= dBFS + 120

#define PIN_WS 4
#define PIN_SCK 5
#define PIN_SD 6

static i2s_chan_handle_t s_rx;

// --- DMA timestamps (written in the I2S interrupt) -------------------------
static volatile int64_t s_ts[TS_RING];
static volatile uint32_t s_cb_count;
static volatile bool s_overflow;

static bool IRAM_ATTR on_recv(i2s_chan_handle_t h, i2s_event_data_t *e, void *ctx)
{
    s_ts[s_cb_count % TS_RING] = esp_timer_get_time();   // time of the LAST sample in this buffer
    s_cb_count++;
    return false;
}

static bool IRAM_ATTR on_overflow(i2s_chan_handle_t h, i2s_event_data_t *e, void *ctx)
{
    s_overflow = true;
    return false;
}

// --- sample number -> local time ------------------------------------------
// A line through the per-buffer stamps: smooths interrupt latency jitter.
static int64_t s_line_idx;        // sample index of the line's anchor
static double s_line_t;           // local us at that sample
static double s_us_per_sample = 1e6 / FS;
static bool s_line_ok;

static void line_update(int64_t last_idx, int64_t raw_t)
{
    if (!s_line_ok) {
        s_line_idx = last_idx;
        s_line_t = (double)raw_t;
        s_line_ok = true;
        return;
    }
    const double pred = s_line_t + (double)(last_idx - s_line_idx) * s_us_per_sample;
    const double resid = (double)raw_t - pred;
    if (fabs(resid) > 2000) {          // a big jump: something stalled; start a new line
        s_line_idx = last_idx;
        s_line_t = (double)raw_t;
        return;
    }
    s_line_t = pred + 0.05 * resid;
    s_line_idx = last_idx;
    s_us_per_sample += 1e-6 * resid / FRAMES;    // learns the true sample rate vs. the crystal
}

static int64_t sample_local_us(double idx)
{
    return (int64_t)llround(s_line_t + (idx - (double)s_line_idx) * s_us_per_sample);
}

// --- decimation filter -----------------------------------------------------
static float s_fir[FIR_TAPS];
static float s_hist[FIR_TAPS];
static int s_hist_pos, s_decim_phase;

static void fir_init(void)
{
    const double fc = 3400.0 / FS;   // cutoff, cycles per sample
    double sum = 0;
    for (int i = 0; i < FIR_TAPS; i++) {
        const double m = i - (FIR_TAPS - 1) / 2.0;
        const double sinc = m == 0 ? 2 * fc : sin(2 * M_PI * fc * m) / (M_PI * m);
        const double w = 0.54 - 0.46 * cos(2 * M_PI * i / (FIR_TAPS - 1));
        s_fir[i] = (float)(sinc * w);
        sum += s_fir[i];
    }
    for (int i = 0; i < FIR_TAPS; i++) s_fir[i] /= (float)sum;
}

// --- detectors (large: static, not on the stack) ----------------------------
static ntw_impulse_t s_imp;
static ntw_siren_t s_siren;
static ntw_impulse_event_t s_imp_ev[4];
static ntw_siren_event_t s_siren_ev;
static ntw_detection_t s_det;
static float s_buf48[FRAMES];
static float s_buf8[FRAMES / DECIM];
static int32_t s_raw[FRAMES];

static int64_t to_utc(double idx48)
{
    return gps_clock_utc_us(sample_local_us(idx48));
}

static void report_impulse(const ntw_impulse_event_t *e)
{
    const int64_t t = to_utc((double)e->onset_sample);
    if (!t) { ESP_LOGW(TAG, "bang heard, but the clock isn't set yet (no GPS, no server time)"); return; }
    const ntw_class_t c = classifier_impulse(e);
    memset(&s_det, 0, sizeof s_det);
    s_det.type = c.type;
    s_det.confidence = c.confidence;
    s_det.peak_db = e->peak_dbfs + SPL_OFFSET;
    s_det.onset_utc_us = t;
    ESP_LOGI(TAG, "bang: %s %.0f dB, snr %.0f dB, rise %.1f ms%s", ntw_type_key(c.type), s_det.peak_db, e->snr_db,
             e->rise_ms, e->clipped ? " (clipped)" : "");
    uplink_send(&s_det);
}

// 8 kHz sample m came from 48 kHz input DECIM*m + DECIM-1, delayed by the filter.
static double idx8_to_48(int64_t m) { return (double)(m * DECIM + DECIM - 1) - (FIR_TAPS - 1) / 2.0; }

static void report_siren(const ntw_siren_event_t *e)
{
    const int64_t t = to_utc(idx8_to_48(e->window_start));
    if (!t) return;
    memset(&s_det, 0, sizeof s_det);
    s_det.type = NTW_SIREN;
    s_det.confidence = e->confidence;
    s_det.peak_db = e->level_dbfs + SPL_OFFSET;
    s_det.onset_utc_us = t;
    s_det.siren_pattern = ntw_siren_pattern_name(e->pattern);
    for (int i = 0; i < e->n_landmarks && i < NTW_MAX_LANDMARKS; i++) {
        s_det.lm[i].t_us = to_utc(idx8_to_48(e->lm[i].t));
        s_det.lm[i].freq_hz = e->lm[i].freq_hz;
        s_det.lm[i].peak = e->lm[i].peak;
        s_det.n_landmarks++;
    }
    ESP_LOGI(TAG, "siren: %s, %.0f-%.0f Hz, %d landmarks", s_det.siren_pattern, e->f_min, e->f_max, s_det.n_landmarks);
    uplink_send(&s_det);
}

static void audio_task(void *arg)
{
    int64_t n48 = 0, n8 = 0;        // global sample counters
    uint32_t read_count = 0;
    fir_init();
    ntw_impulse_init(&s_imp, FS);
    ntw_siren_init(&s_siren, FS / DECIM);

    for (;;) {
        size_t got = 0;
        if (i2s_channel_read(s_rx, s_raw, sizeof s_raw, &got, pdMS_TO_TICKS(1000)) != ESP_OK || got != sizeof s_raw) {
            ESP_LOGW(TAG, "microphone read timeout: check the INMP441 wiring");
            continue;
        }
        const uint32_t cb = s_cb_count;
        if (s_overflow || cb - read_count > TS_RING - 2 || cb <= read_count) {
            // Fell behind (or out of step): jump the sample counters so the
            // detectors see a gap and restart, and re-learn the time line.
            s_overflow = false;
            read_count = cb;
            n48 += FS;                   // any jump works; detectors reset on a gap
            n8 = n48 / DECIM;
            s_line_ok = false;
            continue;
        }
        const int64_t raw_t = s_ts[read_count % TS_RING];
        read_count++;
        line_update(n48 + FRAMES - 1, raw_t);

        // INMP441: 24-bit sample, left-aligned in 32 bits.
        for (int i = 0; i < FRAMES; i++) s_buf48[i] = (float)(s_raw[i] >> 8) / 8388608.0f;

        const int ni = ntw_impulse_process(&s_imp, s_buf48, FRAMES, n48, s_imp_ev, 4);
        for (int i = 0; i < ni; i++) report_impulse(&s_imp_ev[i]);

        int n_out = 0;
        for (int i = 0; i < FRAMES; i++) {
            s_hist[s_hist_pos] = s_buf48[i];
            s_hist_pos = (s_hist_pos + 1) % FIR_TAPS;
            if (++s_decim_phase < DECIM) continue;
            s_decim_phase = 0;
            float acc = 0;
            for (int k = 0; k < FIR_TAPS; k++) acc += s_fir[k] * s_hist[(s_hist_pos + k) % FIR_TAPS];
            s_buf8[n_out++] = acc;
        }
        if (ntw_siren_process(&s_siren, s_buf8, (size_t)n_out, n8, &s_siren_ev)) report_siren(&s_siren_ev);
        n48 += FRAMES;
        n8 += n_out;
    }
}

void audio_start(void)
{
    i2s_chan_config_t chan = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    chan.dma_desc_num = DESC;
    chan.dma_frame_num = FRAMES;
    ESP_ERROR_CHECK(i2s_new_channel(&chan, NULL, &s_rx));
    i2s_std_config_t std = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(FS),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = { .mclk = I2S_GPIO_UNUSED, .bclk = PIN_SCK, .ws = PIN_WS, .dout = I2S_GPIO_UNUSED, .din = PIN_SD },
    };
    std.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;   // L/R pin tied to GND
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_rx, &std));
    const i2s_event_callbacks_t cbs = { .on_recv = on_recv, .on_recv_q_ovf = on_overflow };
    ESP_ERROR_CHECK(i2s_channel_register_event_callback(s_rx, &cbs, NULL));
    ESP_ERROR_CHECK(i2s_channel_enable(s_rx));
    // Core 1, high priority: audio must never wait for the network (core 0).
    xTaskCreatePinnedToCore(audio_task, "audio", 8192, NULL, 10, NULL, 1);
    ESP_LOGI(TAG, "INMP441 on I2S0 (WS %d, SCK %d, SD %d), %d Hz", PIN_WS, PIN_SCK, PIN_SD, FS);
}
