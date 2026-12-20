// Wi-Fi station. See net.h.
#include "net.h"

#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/timers.h"

static const char *TAG = "net";
#define UP_BIT BIT0

static EventGroupHandle_t s_events;
static TimerHandle_t s_retry;
static uint32_t s_backoff_ms = 1000;

bool net_has_credentials(void)
{
    wifi_config_t c = { 0 };
    return esp_wifi_get_config(WIFI_IF_STA, &c) == ESP_OK && c.sta.ssid[0];
}

static void retry_cb(TimerHandle_t t)
{
    if (net_has_credentials()) esp_wifi_connect();
}

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        if (net_has_credentials()) esp_wifi_connect();
        else ESP_LOGW(TAG, "No Wi-Fi yet: set it up from the app over Bluetooth");
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(s_events, UP_BIT);
        const wifi_event_sta_disconnected_t *d = data;
        ESP_LOGW(TAG, "Wi-Fi lost (reason %d), retry in %lu ms", d->reason, (unsigned long)s_backoff_ms);
        xTimerChangePeriod(s_retry, pdMS_TO_TICKS(s_backoff_ms), 0);
        xTimerStart(s_retry, 0);
        s_backoff_ms = s_backoff_ms * 2 > 60000 ? 60000 : s_backoff_ms * 2;
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *e = data;
        ESP_LOGI(TAG, "online, IP " IPSTR, IP2STR(&e->ip_info.ip));
        s_backoff_ms = 1000;
        xEventGroupSetBits(s_events, UP_BIT);
    }
}

void net_start(void)
{
    s_events = xEventGroupCreate();
    s_retry = xTimerCreate("wifi_retry", pdMS_TO_TICKS(1000), pdFALSE, NULL, retry_cb);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_FLASH));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
}

bool net_is_up(void) { return s_events && (xEventGroupGetBits(s_events) & UP_BIT); }

bool net_wait_up(uint32_t timeout_ms)
{
    return xEventGroupWaitBits(s_events, UP_BIT, pdFALSE, pdTRUE, pdMS_TO_TICKS(timeout_ms)) & UP_BIT;
}

void net_link(ntw_link_t *out)
{
    memset(out, 0, sizeof *out);
    out->up = net_is_up();
    out->uplink = "wifi";
    wifi_ap_record_t ap;
    if (out->up && esp_wifi_sta_get_ap_info(&ap) == ESP_OK) out->rssi = ap.rssi;
}
