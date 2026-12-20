// GPS + PPS clock. See gps_clock.h.
#include "gps_clock.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "gps";

#define GPS_UART UART_NUM_1
#define GPS_RX_PIN 18
#define GPS_TX_PIN 17
#define PPS_PIN 7
#define GPS_BAUD 9600

static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

// Written by the PPS interrupt.
static volatile int64_t s_edge, s_prev_edge;
static volatile uint32_t s_edges;

// Clock model (under s_mux).
static double s_period_us = 1e6;      // local microseconds per real second
static int s_good_pulses;
static int64_t s_anchor_local, s_anchor_utc;   // a PPS edge and its UTC time
static int64_t s_anchored_edge;
static bool s_pps_anchor;
static int64_t s_server_offset;                  // utc - local, when only the server's time is known
static bool s_server_known;

// Position (under s_mux).
static ntw_gps_status_t s_status;

static void IRAM_ATTR pps_isr(void *arg)
{
    const int64_t now = esp_timer_get_time();
    portENTER_CRITICAL_ISR(&s_mux);
    s_prev_edge = s_edge;
    s_edge = now;
    s_edges++;
    portEXIT_CRITICAL_ISR(&s_mux);
}

// Days since 1970-01-01 for a civil date (no time zones involved).
static int64_t days_from_civil(int y, unsigned m, unsigned d)
{
    y -= m <= 2;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = (unsigned)(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + (int64_t)doe - 719468;
}

static double nmea_coord(const char *v, const char *hemi)
{
    if (!v[0]) return NAN;
    const double raw = atof(v);
    const int deg = (int)(raw / 100);
    double out = deg + (raw - deg * 100) / 60.0;
    if (hemi[0] == 'S' || hemi[0] == 'W') out = -out;
    return out;
}

static bool nmea_checksum_ok(const char *line)
{
    const char *star = strchr(line, '*');
    if (line[0] != '$' || !star) return false;
    uint8_t c = 0;
    for (const char *p = line + 1; p < star; p++) c ^= (uint8_t)*p;
    return (uint8_t)strtol(star + 1, NULL, 16) == c;
}

// Split a sentence into fields in place (empty fields kept).
static int split(char *line, char **f, int max)
{
    int n = 0;
    char *star = strchr(line, '*');
    if (star) *star = 0;
    f[n++] = line;
    for (char *p = line; *p && n < max; p++) {
        if (*p == ',') { *p = 0; f[n++] = p + 1; }
    }
    return n;
}

static void on_rmc(char **f, int n, int64_t received_local)
{
    if (n < 10) return;
    const bool valid = f[2][0] == 'A';
    portENTER_CRITICAL(&s_mux);
    s_status.fix = valid && s_status.fix;   // GGA decides the fix; RMC can only clear it
    if (valid) {
        const double lat = nmea_coord(f[3], f[4]), lon = nmea_coord(f[5], f[6]);
        if (!isnan(lat) && !isnan(lon)) { s_status.lat = lat; s_status.lon = lon; }
    }
    portEXIT_CRITICAL(&s_mux);
    if (!valid || strlen(f[1]) < 6 || strlen(f[9]) != 6) return;

    const int hh = (f[1][0] - '0') * 10 + f[1][1] - '0', mi = (f[1][2] - '0') * 10 + f[1][3] - '0',
              ss = (f[1][4] - '0') * 10 + f[1][5] - '0';
    const int dd = (f[9][0] - '0') * 10 + f[9][1] - '0', mo = (f[9][2] - '0') * 10 + f[9][3] - '0',
              yy = (f[9][4] - '0') * 10 + f[9][5] - '0';
    const int64_t utc_s = days_from_civil(2000 + yy, (unsigned)mo, (unsigned)dd) * 86400 + hh * 3600 + mi * 60 + ss;

    portENTER_CRITICAL(&s_mux);
    const int64_t edge = s_edge;
    // The RMC for second T arrives a few hundred ms after the PPS edge that started T.
    if (edge && received_local - edge < 950000 && edge != s_anchored_edge) {
        s_anchor_local = edge;
        s_anchor_utc = utc_s * 1000000LL;
        s_anchored_edge = edge;
        s_pps_anchor = true;
    }
    portEXIT_CRITICAL(&s_mux);
}

static void on_gga(char **f, int n)
{
    if (n < 9) return;
    portENTER_CRITICAL(&s_mux);
    s_status.fix = atoi(f[6]) > 0;
    s_status.sats = atoi(f[7]);
    s_status.hdop = f[8][0] ? (float)atof(f[8]) : 99.0f;
    portEXIT_CRITICAL(&s_mux);
}

static void track_pps(void)
{
    // Called about once per line: fold new PPS edges into the rate estimate.
    static uint32_t seen;
    portENTER_CRITICAL(&s_mux);
    if (s_edges != seen) {
        seen = s_edges;
        const int64_t interval = s_edge - s_prev_edge;
        if (s_prev_edge && interval > 999000 && interval < 1001000) {
            s_period_us += 0.1 * ((double)interval - s_period_us);
            if (s_good_pulses < 1000) s_good_pulses++;
        } else {
            s_good_pulses = 0;
        }
    }
    portEXIT_CRITICAL(&s_mux);
}

static void gps_task(void *arg)
{
    char line[128];
    int len = 0;
    uint8_t buf[64];
    for (;;) {
        const int n = uart_read_bytes(GPS_UART, buf, sizeof buf, pdMS_TO_TICKS(200));
        const int64_t now = esp_timer_get_time();
        track_pps();
        for (int i = 0; i < n; i++) {
            const char c = (char)buf[i];
            if (c == '\n' || c == '\r') {
                line[len] = 0;
                if (len > 6 && nmea_checksum_ok(line)) {
                    char *f[24];
                    const int nf = split(line, f, 24);
                    if (!strcmp(f[0] + 3, "RMC")) on_rmc(f, nf, now);
                    else if (!strcmp(f[0] + 3, "GGA")) on_gga(f, nf);
                }
                len = 0;
            } else if (len < (int)sizeof line - 1) {
                line[len++] = c;
            } else {
                len = 0;   // garbage: resync on the next line
            }
        }
    }
}

void gps_clock_start(void)
{
    const uart_config_t cfg = {
        .baud_rate = GPS_BAUD, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(GPS_UART, 2048, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(GPS_UART, &cfg));
    ESP_ERROR_CHECK(uart_set_pin(GPS_UART, GPS_TX_PIN, GPS_RX_PIN, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));

    const gpio_config_t io = {
        .pin_bit_mask = 1ULL << PPS_PIN, .mode = GPIO_MODE_INPUT, .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_POSEDGE,
    };
    ESP_ERROR_CHECK(gpio_config(&io));
    esp_err_t err = gpio_install_isr_service(ESP_INTR_FLAG_IRAM);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) ESP_ERROR_CHECK(err);   // already installed is fine
    ESP_ERROR_CHECK(gpio_isr_handler_add(PPS_PIN, pps_isr, NULL));

    xTaskCreatePinnedToCore(gps_task, "gps", 4096, NULL, 6, NULL, 0);
    ESP_LOGI(TAG, "GPS on UART1 (RX %d, TX %d), PPS on GPIO %d", GPS_RX_PIN, GPS_TX_PIN, PPS_PIN);
}

void gps_clock_status(ntw_gps_status_t *out)
{
    const int64_t now = esp_timer_get_time();
    portENTER_CRITICAL(&s_mux);
    *out = s_status;
    const bool recent_pps = s_edge && now - s_edge < 2000000;
    const bool recent_anchor = s_pps_anchor && now - s_anchor_local < 2100000;
    out->pps_synced = s_status.fix && recent_pps && recent_anchor && s_good_pulses >= 3;
    out->utc_known = recent_anchor || s_server_known || s_pps_anchor;
    portEXIT_CRITICAL(&s_mux);
}

int64_t gps_clock_utc_us(int64_t local_us)
{
    int64_t out = 0;
    const int64_t now = esp_timer_get_time();
    portENTER_CRITICAL(&s_mux);
    if (s_pps_anchor && now - s_anchor_local < 10000000) {
        // Scale the local time since the last anchored edge by the measured crystal rate.
        out = s_anchor_utc + (int64_t)llround((double)(local_us - s_anchor_local) * 1e6 / s_period_us);
    } else if (s_server_known) {
        out = local_us + s_server_offset;
    } else if (s_pps_anchor) {
        out = s_anchor_utc + (local_us - s_anchor_local);   // stale GPS anchor: better than nothing
    }
    portEXIT_CRITICAL(&s_mux);
    return out;
}

void gps_clock_set_from_server(int64_t server_utc_us, int64_t local_us_at_receive)
{
    portENTER_CRITICAL(&s_mux);
    s_server_offset = server_utc_us - local_us_at_receive;
    s_server_known = true;
    portEXIT_CRITICAL(&s_mux);
}
