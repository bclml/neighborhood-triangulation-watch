// OTA. See ota.h.
#include "ota.h"

#include <stdlib.h>
#include <string.h>

#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/sha256.h"
#include "net.h"
#include "settings.h"

static const char *TAG = "ota";
#define CHECK_EVERY_US (24LL * 3600 * 1000000)
#define FIRST_CHECK_US (120LL * 1000000)
#define CONFIRM_AFTER_US (600LL * 1000000)

static bool s_confirmed;

static void confirm(const char *why)
{
    if (s_confirmed) return;
    s_confirmed = true;
    esp_ota_img_states_t st;
    if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY) {
        esp_ota_mark_app_valid_cancel_rollback();
        ESP_LOGI(TAG, "new firmware confirmed (%s)", why);
    }
}

void ota_heartbeat_ok(void) { confirm("heartbeat ok"); }

static int http_get(const char *url, char *out, int cap)
{
    esp_http_client_config_t cfg = { .url = url, .timeout_ms = 15000, .crt_bundle_attach = esp_crt_bundle_attach };
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (!c) return -1;
    int status = -1, len = 0;
    if (esp_http_client_open(c, 0) == ESP_OK) {
        esp_http_client_fetch_headers(c);
        status = esp_http_client_get_status_code(c);
        int n;
        while (len < cap - 1 && (n = esp_http_client_read(c, out + len, cap - 1 - len)) > 0) len += n;
    }
    out[len] = 0;
    esp_http_client_cleanup(c);
    return status;
}

static bool hex_eq(const uint8_t *digest, const char *hex)
{
    static const char *H = "0123456789abcdef";
    if (strlen(hex) != 64) return false;
    for (int i = 0; i < 32; i++) {
        if (hex[2 * i] != H[digest[i] >> 4] || hex[2 * i + 1] != H[digest[i] & 15]) return false;
    }
    return true;
}

/** Download into the idle slot while hashing; switch only if the hash matches. */
static esp_err_t install(const char *url, const char *sha_hex)
{
    const esp_partition_t *slot = esp_ota_get_next_update_partition(NULL);
    if (!slot) return ESP_ERR_NOT_FOUND;
    esp_http_client_config_t cfg = { .url = url, .timeout_ms = 30000, .crt_bundle_attach = esp_crt_bundle_attach };
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (!c) return ESP_FAIL;
    esp_err_t err = esp_http_client_open(c, 0);
    if (err != ESP_OK) { esp_http_client_cleanup(c); return err; }
    esp_http_client_fetch_headers(c);
    if (esp_http_client_get_status_code(c) != 200) { esp_http_client_cleanup(c); return ESP_FAIL; }

    esp_ota_handle_t ota;
    err = esp_ota_begin(slot, OTA_SIZE_UNKNOWN, &ota);
    if (err != ESP_OK) { esp_http_client_cleanup(c); return err; }
    mbedtls_sha256_context sha;
    mbedtls_sha256_init(&sha);
    mbedtls_sha256_starts(&sha, 0);
    char *buf = malloc(4096);
    int n, total = 0;
    while (buf && (n = esp_http_client_read(c, buf, 4096)) > 0) {
        mbedtls_sha256_update(&sha, (const unsigned char *)buf, (size_t)n);
        if ((err = esp_ota_write(ota, buf, (size_t)n)) != ESP_OK) break;
        total += n;
    }
    free(buf);
    const bool complete = esp_http_client_is_complete_data_received(c);
    esp_http_client_cleanup(c);
    uint8_t digest[32];
    mbedtls_sha256_finish(&sha, digest);
    mbedtls_sha256_free(&sha);

    if (err != ESP_OK || !complete || !hex_eq(digest, sha_hex)) {
        esp_ota_abort(ota);
        ESP_LOGE(TAG, "update rejected (%s, %d bytes)", err != ESP_OK ? esp_err_to_name(err) : !complete ? "incomplete" : "SHA-256 mismatch", total);
        return ESP_ERR_INVALID_CRC;
    }
    if ((err = esp_ota_end(ota)) != ESP_OK) return err;   // also validates the image header/checksum
    return esp_ota_set_boot_partition(slot);
}

static void check(const ntw_settings_t *s)
{
    const char *ver = esp_app_get_description()->version;
    char url[300];
    snprintf(url, sizeof url, "%s/api/firmware/latest?current=%s", s->server_url, ver);
    char *reply = malloc(1024);
    if (!reply) return;
    const int status = http_get(url, reply, 1024);
    cJSON *j = status == 200 ? cJSON_Parse(reply) : NULL;
    free(reply);
    if (!j) { ESP_LOGW(TAG, "update check failed (HTTP %d)", status); return; }

    const cJSON *upd = cJSON_GetObjectItem(j, "update"), *v = cJSON_GetObjectItem(j, "version"),
                *sha = cJSON_GetObjectItem(j, "sha256"), *path = cJSON_GetObjectItem(j, "url");
    if (cJSON_IsTrue(upd) && cJSON_IsString(v) && cJSON_IsString(sha) && cJSON_IsString(path) && strcmp(v->valuestring, ver)) {
        ESP_LOGI(TAG, "updating %s -> %s", ver, v->valuestring);
        // The server gives a path; full URLs are allowed too.
        if (strncmp(path->valuestring, "http", 4) == 0) snprintf(url, sizeof url, "%s", path->valuestring);
        else snprintf(url, sizeof url, "%s%s", s->server_url, path->valuestring);
        if (install(url, sha->valuestring) == ESP_OK) {
            ESP_LOGI(TAG, "update installed, restarting");
            cJSON_Delete(j);
            vTaskDelay(pdMS_TO_TICKS(500));
            esp_restart();
        }
    } else {
        ESP_LOGI(TAG, "firmware %s is current", ver);
    }
    cJSON_Delete(j);
}

static void ota_task(void *arg)
{
    int64_t next = esp_timer_get_time() + FIRST_CHECK_US;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(10000));
        const int64_t now = esp_timer_get_time();
        if (now > CONFIRM_AFTER_US) confirm("ran 10 min");
        if (now < next || !net_is_up()) continue;
        ntw_settings_t s;
        settings_get(&s);
        if (s.provisioned) check(&s);
        next = now + CHECK_EVERY_US;
    }
}

void ota_start(void)
{
    const esp_partition_t *p = esp_ota_get_running_partition();
    ESP_LOGI(TAG, "running %s from %s", esp_app_get_description()->version, p ? p->label : "?");
    xTaskCreatePinnedToCore(ota_task, "ota", 6144, NULL, 3, NULL, 0);
}
