// Node settings. See settings.h.
#include "settings.h"

#include <stdlib.h>
#include <string.h>

#include "cJSON.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "nvs.h"
#include "nvs_flash.h"

static const char *TAG = "settings";
#define CFG_PART "ntwcfg"
#define CFG_NS "ntw"
#define RT_NS "ntw_rt"

static ntw_settings_t s_cur;
static SemaphoreHandle_t s_lock;

static void copy_str(char *dst, size_t len, const cJSON *item)
{
    if (cJSON_IsString(item) && item->valuestring) {
        strncpy(dst, item->valuestring, len - 1);
        dst[len - 1] = 0;
    } else {
        dst[0] = 0;
    }
}

static int num_or(const cJSON *item, int dflt) { return cJSON_IsNumber(item) ? item->valueint : dflt; }

/** Parse the config part of a heartbeat reply into *s (fields not present are left alone). */
static bool parse_cfg(const cJSON *root, ntw_settings_t *s)
{
    if (!cJSON_IsObject(root)) return false;
    const cJSON *types = cJSON_GetObjectItem(root, "enabled_types");
    if (cJSON_IsArray(types)) {
        uint32_t mask = 0;
        const cJSON *t;
        cJSON_ArrayForEach(t, types) {
            if (!cJSON_IsString(t)) continue;
            ntw_type_t k = ntw_type_from_key(t->valuestring);
            if (k < NTW_TYPE_COUNT) mask |= 1u << k;
        }
        s->enabled_mask = mask;
    }
    const cJSON *ble = cJSON_GetObjectItem(root, "ble");
    if (cJSON_IsObject(ble)) {
        copy_str(s->ble.name, sizeof s->ble.name, cJSON_GetObjectItem(ble, "name"));
        s->ble.window_s = (uint16_t)num_or(cJSON_GetObjectItem(ble, "window_s"), 10);
        const cJSON *mode = cJSON_GetObjectItem(ble, "window_mode");
        s->ble.window_mode = (cJSON_IsString(mode) && strcmp(mode->valuestring, "master") == 0) ? NTW_WINDOW_MASTER : NTW_WINDOW_OPEN;
        copy_str(s->ble.default_password, sizeof s->ble.default_password, cJSON_GetObjectItem(ble, "default_password"));
        const cJSON *m = cJSON_GetObjectItem(ble, "master");
        s->ble.master_set = cJSON_IsObject(m);
        if (s->ble.master_set) {
            copy_str(s->ble.master_salt_hex, sizeof s->ble.master_salt_hex, cJSON_GetObjectItem(m, "salt"));
            copy_str(s->ble.master_hash_hex, sizeof s->ble.master_hash_hex, cJSON_GetObjectItem(m, "hash"));
            s->ble.master_iter = (uint32_t)num_or(cJSON_GetObjectItem(m, "iter"), 20000);
        } else {
            s->ble.master_salt_hex[0] = s->ble.master_hash_hex[0] = 0;
            s->ble.master_iter = 0;
        }
    }
    const cJSON *relay = cJSON_GetObjectItem(root, "relay");
    if (cJSON_IsObject(relay)) {
        s->relay.enabled = cJSON_IsTrue(cJSON_GetObjectItem(relay, "enabled"));
        s->relay.may_relay = cJSON_IsTrue(cJSON_GetObjectItem(relay, "may_relay"));
        copy_str(s->relay.mesh_id, sizeof s->relay.mesh_id, cJSON_GetObjectItem(relay, "mesh_id"));
        copy_str(s->relay.mesh_key, sizeof s->relay.mesh_key, cJSON_GetObjectItem(relay, "mesh_key"));
        s->relay.max_hops = (uint8_t)num_or(cJSON_GetObjectItem(relay, "max_hops"), 3);
    }
    const cJSON *vpn = cJSON_GetObjectItem(root, "vpn");
    if (cJSON_IsObject(vpn)) {
        memset(&s->vpn, 0, sizeof s->vpn);
        s->vpn.enabled = cJSON_IsTrue(cJSON_GetObjectItem(vpn, "enabled"));
        copy_str(s->vpn.address, sizeof s->vpn.address, cJSON_GetObjectItem(vpn, "address"));
        copy_str(s->vpn.private_key, sizeof s->vpn.private_key, cJSON_GetObjectItem(vpn, "private_key"));
        copy_str(s->vpn.server_public_key, sizeof s->vpn.server_public_key, cJSON_GetObjectItem(vpn, "server_public_key"));
        copy_str(s->vpn.endpoint, sizeof s->vpn.endpoint, cJSON_GetObjectItem(vpn, "endpoint"));
        copy_str(s->vpn.allowed_ips, sizeof s->vpn.allowed_ips, cJSON_GetObjectItem(vpn, "allowed_ips"));
        copy_str(s->vpn.server_url, sizeof s->vpn.server_url, cJSON_GetObjectItem(vpn, "server_url"));
        s->vpn.keepalive = (uint16_t)num_or(cJSON_GetObjectItem(vpn, "persistent_keepalive"), 25);
    }
    return true;
}

static esp_err_t read_str(nvs_handle_t h, const char *key, char *out, size_t len)
{
    size_t n = len;
    esp_err_t err = nvs_get_str(h, key, out, &n);
    if (err != ESP_OK) out[0] = 0;
    return err;
}

/** Read a string of any length (caller frees). */
static char *read_alloc(nvs_handle_t h, const char *key)
{
    size_t n = 0;
    if (nvs_get_str(h, key, NULL, &n) != ESP_OK || !n) return NULL;
    char *buf = malloc(n);
    if (buf && nvs_get_str(h, key, buf, &n) != ESP_OK) { free(buf); buf = NULL; }
    return buf;
}

esp_err_t settings_init(void)
{
    s_lock = xSemaphoreCreateMutex();
    memset(&s_cur, 0, sizeof s_cur);
    s_cur.enabled_mask = (1u << NTW_TYPE_COUNT) - 1;   // until the server says otherwise
    s_cur.ble.window_s = 10;

    // 1) Factory settings from the flasher.
    char *cfg = NULL;
    esp_err_t err = nvs_flash_init_partition(CFG_PART);
    nvs_handle_t h;
    if (err == ESP_OK && (err = nvs_open_from_partition(CFG_PART, CFG_NS, NVS_READONLY, &h)) == ESP_OK) {
        uint8_t ver = 0;
        nvs_get_u8(h, "ver", &ver);
        read_str(h, "node_id", s_cur.node_id, sizeof s_cur.node_id);
        read_str(h, "token", s_cur.token, sizeof s_cur.token);
        read_str(h, "server_url", s_cur.server_url, sizeof s_cur.server_url);
        cfg = read_alloc(h, "cfg");
        nvs_close(h);
        s_cur.provisioned = s_cur.node_id[0] && s_cur.token[0] && s_cur.server_url[0];
        if (ver != 1) ESP_LOGW(TAG, "ntwcfg format %u; this firmware expects 1", ver);
    }
    if (!s_cur.provisioned) {
        ESP_LOGE(TAG, "No node identity. Flash this board from the dashboard's Flash tab.");
    }

    // 2) Newer config from heartbeats wins over the factory copy.
    if ((err = nvs_open(RT_NS, NVS_READONLY, &h)) == ESP_OK) {
        char *rt = read_alloc(h, "cfg");
        nvs_close(h);
        if (rt) { free(cfg); cfg = rt; }
    }
    if (cfg) {
        cJSON *root = cJSON_Parse(cfg);
        parse_cfg(root, &s_cur);
        cJSON_Delete(root);
        free(cfg);
    }
    ESP_LOGI(TAG, "node %s, server %s, %d types enabled", s_cur.provisioned ? s_cur.node_id : "(none)",
             s_cur.server_url, __builtin_popcount(s_cur.enabled_mask));
    return ESP_OK;
}

void settings_get(ntw_settings_t *out)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    *out = s_cur;
    xSemaphoreGive(s_lock);
}

bool settings_type_enabled(ntw_type_t t)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    bool on = t < NTW_TYPE_COUNT && (s_cur.enabled_mask & (1u << t));
    xSemaphoreGive(s_lock);
    return on;
}

bool settings_apply_json(const char *json)
{
    cJSON *root = cJSON_Parse(json);
    if (!root) return false;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    ntw_settings_t next = s_cur;
    parse_cfg(root, &next);
    const bool changed = memcmp(&next, &s_cur, sizeof next) != 0;
    if (changed) s_cur = next;
    xSemaphoreGive(s_lock);

    if (changed) {
        // Keep only the config keys (not ok/server_time_us) for the next boot.
        cJSON *keep = cJSON_CreateObject();
        const char *keys[] = { "enabled_types", "ble", "relay", "vpn" };
        for (int i = 0; i < 4; i++) {
            cJSON *it = cJSON_GetObjectItem(root, keys[i]);
            if (it) cJSON_AddItemToObject(keep, keys[i], cJSON_Duplicate(it, 1));
        }
        char *txt = cJSON_PrintUnformatted(keep);
        nvs_handle_t h;
        if (txt && nvs_open(RT_NS, NVS_READWRITE, &h) == ESP_OK) {
            nvs_set_str(h, "cfg", txt);
            nvs_commit(h);
            nvs_close(h);
        }
        cJSON_free(txt);
        cJSON_Delete(keep);
        ESP_LOGI(TAG, "config updated from server");
    }
    cJSON_Delete(root);
    return changed;
}

void settings_owner_password(char *out, int len)
{
    nvs_handle_t h;
    out[0] = 0;
    if (nvs_open(RT_NS, NVS_READONLY, &h) == ESP_OK) {
        read_str(h, "ble_pw", out, (size_t)len);
        nvs_close(h);
    }
    if (!out[0]) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        strncpy(out, s_cur.ble.default_password, (size_t)len - 1);
        out[len - 1] = 0;
        xSemaphoreGive(s_lock);
    }
}

esp_err_t settings_set_owner_password(const char *pw)
{
    nvs_handle_t h;
    esp_err_t err = nvs_open(RT_NS, NVS_READWRITE, &h);
    if (err != ESP_OK) return err;
    err = nvs_set_str(h, "ble_pw", pw);
    if (err == ESP_OK) err = nvs_commit(h);
    nvs_close(h);
    return err;
}

esp_err_t settings_factory_reset(void)
{
    ESP_LOGW(TAG, "Reset: erasing Wi-Fi, Bluetooth password and runtime config");
    return nvs_flash_erase();   // the default "nvs" partition only; ntwcfg (identity) stays
}
