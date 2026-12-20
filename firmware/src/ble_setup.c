// Bluetooth setup. See ble_setup.h.
#include "ble_setup.h"

#include <stdlib.h>
#include <string.h>

#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "gps_clock.h"
#include "net.h"
#include "protocomm.h"
#include "settings.h"
#include "uplink.h"
#include "wifi_provisioning/manager.h"
#include "wifi_provisioning/scheme_ble.h"

static const char *TAG = "ble";

typedef enum { EV_WINDOW_END = 1, EV_RESTART = 2, EV_RESET = 4 } ble_ev_t;
static TaskHandle_t s_task;
static char s_pop[72];             // must outlive the provisioning session
static char s_caps_buf[3][80];

static esp_err_t ctl_handler(uint32_t session_id, const uint8_t *in, ssize_t inlen, uint8_t **out, ssize_t *outlen, void *ctx)
{
    cJSON *req = cJSON_ParseWithLength((const char *)in, (size_t)inlen);
    cJSON *resp = cJSON_CreateObject();
    const cJSON *op = req ? cJSON_GetObjectItem(req, "op") : NULL;
    const char *o = cJSON_IsString(op) ? op->valuestring : "";

    if (!strcmp(o, "status")) {
        ntw_settings_t s;
        ntw_gps_status_t g;
        ntw_link_t l;
        uint32_t sent, dropped;
        int64_t last_hb;
        settings_get(&s);
        gps_clock_status(&g);
        net_link(&l);
        uplink_stats(&sent, &dropped, &last_hb);
        cJSON_AddBoolToObject(resp, "ok", true);
        cJSON_AddStringToObject(resp, "node_id", s.node_id);
        cJSON_AddStringToObject(resp, "firmware", esp_app_get_description()->version);
        cJSON_AddBoolToObject(resp, "wifi", l.up);
        cJSON_AddNumberToObject(resp, "rssi", l.rssi);
        cJSON_AddStringToObject(resp, "uplink", l.uplink);
        cJSON_AddBoolToObject(resp, "gps_lock", g.fix);
        cJSON_AddBoolToObject(resp, "pps_synced", g.pps_synced);
        cJSON_AddNumberToObject(resp, "server_ok_age_s", last_hb ? (double)(esp_timer_get_time() - last_hb) / 1e6 : -1);
        cJSON_AddNumberToObject(resp, "sent", sent);
        cJSON_AddNumberToObject(resp, "dropped", dropped);
    } else if (!strcmp(o, "set_password")) {
        const cJSON *pw = cJSON_GetObjectItem(req, "password");
        const size_t n = cJSON_IsString(pw) ? strlen(pw->valuestring) : 0;
        bool printable = n > 0;
        for (size_t i = 0; i < n; i++) printable &= pw->valuestring[i] > 32 && pw->valuestring[i] < 127;
        if (n >= 8 && n <= 20 && printable && settings_set_owner_password(pw->valuestring) == ESP_OK) {
            cJSON_AddBoolToObject(resp, "ok", true);
            xTaskNotify(s_task, EV_RESTART, eSetBits);   // next session uses the new password
        } else {
            cJSON_AddBoolToObject(resp, "ok", false);
            cJSON_AddStringToObject(resp, "error", "password must be 8-20 printable characters");
        }
    } else if (!strcmp(o, "reset")) {
        cJSON_AddBoolToObject(resp, "ok", true);
        xTaskNotify(s_task, EV_RESET, eSetBits);
    } else {
        cJSON_AddBoolToObject(resp, "ok", false);
        cJSON_AddStringToObject(resp, "error", "unknown op");
    }
    char *txt = cJSON_PrintUnformatted(resp);
    cJSON_Delete(resp);
    cJSON_Delete(req);
    if (!txt) return ESP_ERR_NO_MEM;
    *out = (uint8_t *)strdup(txt);      // protocomm frees it with free()
    *outlen = (ssize_t)strlen(txt);
    cJSON_free(txt);
    return *out ? ESP_OK : ESP_ERR_NO_MEM;
}

static void start(bool in_window)
{
    ntw_settings_t s;
    settings_get(&s);
    wifi_prov_mgr_config_t cfg = { .scheme = wifi_prov_scheme_ble, .scheme_event_handler = WIFI_PROV_EVENT_HANDLER_NONE };
    ESP_ERROR_CHECK(wifi_prov_mgr_init(cfg));
    wifi_prov_mgr_disable_auto_stop(1000);   // stay reachable for owner controls after Wi-Fi is set

    wifi_prov_security_t sec = WIFI_PROV_SECURITY_1;
    const char *mode = "owner";
    const char *caps[3];
    int ncaps = 0;
    if (in_window && s.ble.window_mode == NTW_WINDOW_OPEN) {
        sec = WIFI_PROV_SECURITY_0;
        mode = "open";
    } else if (in_window && s.ble.window_mode == NTW_WINDOW_MASTER && s.ble.master_set) {
        strncpy(s_pop, s.ble.master_hash_hex, sizeof s_pop - 1);
        mode = "master";
        snprintf(s_caps_buf[1], sizeof s_caps_buf[1], "salt:%s", s.ble.master_salt_hex);
        snprintf(s_caps_buf[2], sizeof s_caps_buf[2], "iter:%lu", (unsigned long)s.ble.master_iter);
        caps[1] = s_caps_buf[1];
        caps[2] = s_caps_buf[2];
        ncaps = 2;
    } else {
        settings_owner_password(s_pop, sizeof s_pop);
    }
    snprintf(s_caps_buf[0], sizeof s_caps_buf[0], "auth:%s", mode);
    caps[0] = s_caps_buf[0];
    ncaps++;
    wifi_prov_mgr_set_app_info("ntw", esp_app_get_description()->version, caps, (size_t)ncaps);
    wifi_prov_mgr_endpoint_create("ntw-ctl");

    const char *name = s.ble.name[0] ? s.ble.name : "NTW-SETUP";
    esp_err_t err = wifi_prov_mgr_start_provisioning(sec, sec == WIFI_PROV_SECURITY_0 ? NULL : (const void *)s_pop, name, NULL);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Bluetooth setup failed to start: %s", esp_err_to_name(err));
        return;
    }
    wifi_prov_mgr_endpoint_register("ntw-ctl", ctl_handler, NULL);
    ESP_LOGI(TAG, "Bluetooth setup as %s (%s)", name, mode);
}

static void stop(void)
{
    wifi_prov_mgr_deinit();   // keeps the BT controller (no FREE_* handler), so it can start again
}

static void ble_task(void *arg)
{
    ntw_settings_t s;
    settings_get(&s);
    const bool window = s.ble.window_s > 0;
    start(window);
    if (window) {
        ESP_LOGI(TAG, "pairing window open for %u s", s.ble.window_s);
        vTaskDelay(pdMS_TO_TICKS(1000u * s.ble.window_s));
        xTaskNotify(s_task, EV_WINDOW_END, eSetBits);
    }
    for (;;) {
        uint32_t ev = 0;
        xTaskNotifyWait(0, UINT32_MAX, &ev, portMAX_DELAY);
        if (ev & EV_RESET) {
            vTaskDelay(pdMS_TO_TICKS(1000));      // let the reply reach the phone
            stop();
            settings_factory_reset();
            esp_restart();
        }
        if (ev & (EV_WINDOW_END | EV_RESTART)) {
            vTaskDelay(pdMS_TO_TICKS(500));
            stop();
            start(false);
        }
    }
}

void ble_setup_start(void)
{
    xTaskCreatePinnedToCore(ble_task, "ble_setup", 6144, NULL, 4, &s_task, 0);
}
