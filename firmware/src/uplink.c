// Detections + heartbeat. See uplink.h.
#include "uplink.h"

#include <string.h>

#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "gps_clock.h"
#include "net.h"
#include "ota.h"
#include "settings.h"

static const char *TAG = "uplink";
#define QUEUE_LEN 6
#define HEARTBEAT_S 60
#define REPLY_MAX 4096

static QueueHandle_t s_q;
static uint32_t s_sent, s_dropped;
static int64_t s_last_hb_ok;

void uplink_stats(uint32_t *sent, uint32_t *dropped, int64_t *last_hb)
{
    *sent = s_sent;
    *dropped = s_dropped;
    *last_hb = s_last_hb_ok;
}

void uplink_send(const ntw_detection_t *d)
{
    if (!s_q || !settings_type_enabled(d->type)) return;
    if (xQueueSend(s_q, d, 0) != pdTRUE) {
        ntw_detection_t old;
        xQueueReceive(s_q, &old, 0);         // drop the oldest
        s_dropped++;
        xQueueSend(s_q, d, 0);
    }
}

typedef struct { char *buf; int len, cap; } reply_t;

static esp_err_t on_http(esp_http_client_event_t *e)
{
    reply_t *r = e->user_data;
    if (e->event_id == HTTP_EVENT_ON_DATA && r && r->len + e->data_len < r->cap) {
        memcpy(r->buf + r->len, e->data, (size_t)e->data_len);
        r->len += e->data_len;
        r->buf[r->len] = 0;
    }
    return ESP_OK;
}

/** POST JSON. Returns the HTTP status (or -1). The reply (if any) goes to reply->buf. */
static int post_json(const char *base, const char *path, const char *body, reply_t *reply)
{
    char url[256];
    snprintf(url, sizeof url, "%s%s", base, path);
    esp_http_client_config_t cfg = {
        .url = url, .method = HTTP_METHOD_POST, .timeout_ms = 10000,
        .event_handler = on_http, .user_data = reply, .crt_bundle_attach = esp_crt_bundle_attach,
    };
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (!c) return -1;
    esp_http_client_set_header(c, "Content-Type", "application/json");
    esp_http_client_set_post_field(c, body, (int)strlen(body));
    const esp_err_t err = esp_http_client_perform(c);
    const int status = err == ESP_OK ? esp_http_client_get_status_code(c) : -1;
    if (err != ESP_OK) ESP_LOGW(TAG, "POST %s failed: %s", path, esp_err_to_name(err));
    esp_http_client_cleanup(c);
    return status;
}

static void add_position(cJSON *o, const ntw_gps_status_t *g)
{
    // Omit lat/lon without a fix: the server then uses the registered address.
    if (g->fix) {
        cJSON_AddNumberToObject(o, "lat", g->lat);
        cJSON_AddNumberToObject(o, "lon", g->lon);
    }
    cJSON_AddBoolToObject(o, "gps_lock", g->fix);
    cJSON_AddBoolToObject(o, "pps_synced", g->pps_synced);
}

static void heartbeat(const ntw_settings_t *s)
{
    ntw_gps_status_t g;
    ntw_link_t link;
    gps_clock_status(&g);
    net_link(&link);

    cJSON *o = cJSON_CreateObject();
    cJSON_AddStringToObject(o, "node_id", s->node_id);
    cJSON_AddStringToObject(o, "auth_token", s->token);
    add_position(o, &g);
    cJSON_AddStringToObject(o, "firmware", esp_app_get_description()->version);
    cJSON_AddStringToObject(o, "uplink", link.uplink);
    if (link.parent_node[0]) cJSON_AddStringToObject(o, "parent_node", link.parent_node);
    cJSON_AddNumberToObject(o, "hops", link.hops);
    cJSON_AddNumberToObject(o, "relay_children", link.relay_children);
    char *body = cJSON_PrintUnformatted(o);
    cJSON_Delete(o);

    static char buf[REPLY_MAX];
    reply_t r = { .buf = buf, .cap = sizeof buf };
    buf[0] = 0;
    // Heartbeats always use the normal address: the server accepts them with or
    // without the VPN, so a node can always fetch its tunnel config.
    const int status = post_json(s->server_url, "/api/nodes/heartbeat", body, &r);
    const int64_t now = esp_timer_get_time();
    cJSON_free(body);

    if (status == 200) {
        s_last_hb_ok = now;
        cJSON *root = cJSON_Parse(buf);
        const cJSON *t = root ? cJSON_GetObjectItem(root, "server_time_us") : NULL;
        if (cJSON_IsNumber(t)) gps_clock_set_from_server((int64_t)t->valuedouble, now);
        cJSON_Delete(root);
        settings_apply_json(buf);
        ota_heartbeat_ok();
    } else if (status == 401) {
        ESP_LOGE(TAG, "Server refused this node's token. Re-flash it from the dashboard's Flash tab.");
    } else {
        ESP_LOGW(TAG, "heartbeat: HTTP %d", status);
    }
}

static void send_detection(const ntw_settings_t *s, const ntw_detection_t *d)
{
    ntw_gps_status_t g;
    gps_clock_status(&g);
    cJSON *o = cJSON_CreateObject();
    cJSON_AddStringToObject(o, "node_id", s->node_id);
    cJSON_AddStringToObject(o, "auth_token", s->token);
    add_position(o, &g);
    cJSON_AddStringToObject(o, "event_type", ntw_type_key(d->type));
    cJSON_AddNumberToObject(o, "confidence", d->confidence < 0 ? 0 : d->confidence > 1 ? 1 : d->confidence);
    if (d->peak_db > 0) cJSON_AddNumberToObject(o, "peak_db", d->peak_db > 200 ? 200 : d->peak_db);
    cJSON_AddNumberToObject(o, "onset_microsecond_timestamp", (double)d->onset_utc_us);   // exact up to 2^53
    if (d->siren_pattern) cJSON_AddStringToObject(o, "siren_pattern", d->siren_pattern);
    if (d->n_landmarks) {
        cJSON *arr = cJSON_AddArrayToObject(o, "landmarks");
        for (int i = 0; i < d->n_landmarks && i < NTW_MAX_LANDMARKS; i++) {
            cJSON *l = cJSON_CreateObject();
            cJSON_AddStringToObject(l, "kind", d->lm[i].peak ? "peak" : "trough");
            cJSON_AddNumberToObject(l, "t_us", (double)d->lm[i].t_us);
            cJSON_AddNumberToObject(l, "freq_hz", d->lm[i].freq_hz);
            cJSON_AddItemToArray(arr, l);
        }
    }
    char *body = cJSON_PrintUnformatted(o);
    cJSON_Delete(o);

    // VPN: detections must come from the tunnel address. The on-device tunnel
    // isn't implemented yet, so a node switched to VPN gets 403 here.
    const char *base = (s->vpn.enabled && s->vpn.server_url[0]) ? s->vpn.server_url : s->server_url;
    const int status = post_json(base, "/api/detections", body, NULL);
    cJSON_free(body);
    if (status == 200) s_sent++;
    else if (status == 403) ESP_LOGW(TAG, "detection refused: node is set to VPN but the tunnel isn't supported by this firmware yet");
    else ESP_LOGW(TAG, "detection: HTTP %d", status);
}

static void uplink_task(void *arg)
{
    ntw_settings_t s;
    int64_t next_hb = 0;
    ntw_detection_t *d = malloc(sizeof *d);
    for (;;) {
        settings_get(&s);
        if (!s.provisioned || !net_is_up()) {
            xQueueReset(s_q);          // nothing to send to; don't replay old events later
            net_wait_up(5000);
            continue;
        }
        const int64_t now = esp_timer_get_time();
        if (now >= next_hb) {
            heartbeat(&s);
            next_hb = now + HEARTBEAT_S * 1000000LL;
        }
        const int64_t wait_us = next_hb - esp_timer_get_time();
        if (xQueueReceive(s_q, d, pdMS_TO_TICKS(wait_us > 0 ? wait_us / 1000 : 0)) == pdTRUE) {
            send_detection(&s, d);
        }
    }
}

void uplink_start(void)
{
    s_q = xQueueCreate(QUEUE_LEN, sizeof(ntw_detection_t));
    xTaskCreatePinnedToCore(uplink_task, "uplink", 8192, NULL, 5, NULL, 0);
}
