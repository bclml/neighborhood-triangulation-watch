// Neighborhood Triangulation Watch: sensor node firmware (ESP32-S3, ESP-IDF 5.5).
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Boot order and what each module does:
//   settings   identity from the flasher (ntwcfg) + newest config (nvs)     settings.c
//   gps_clock  GPS position + PPS-disciplined microsecond UTC clock         gps_clock.c
//   net        Wi-Fi station (credentials came over Bluetooth)              net.c
//   ble_setup  Bluetooth: Wi-Fi setup, owner password, reset                ble_setup.c
//   audio      INMP441 -> impulse + siren detectors (RAM only)              audio.c, dsp/
//   uplink     detections + 60 s heartbeat to the server                    uplink.c
//   ota        24 h update check, SHA-256 verified, rollback                ota.c
// Not implemented yet: relay mesh (ESP-Mesh-Lite) and the WireGuard tunnel.
// The contract with the server: docs/wiki/Node-Telemetry-Protocol.md.
#include "audio.h"
#include "ble_setup.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "gps_clock.h"
#include "net.h"
#include "nvs_flash.h"
#include "ota.h"
#include "settings.h"
#include "uplink.h"

static const char *TAG = "main";

void app_main(void)
{
    ESP_LOGI(TAG, "Neighborhood Triangulation Watch node %s", esp_app_get_description()->version);
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    settings_init();
    gps_clock_start();
    net_start();
    ble_setup_start();
    audio_start();
    uplink_start();
    ota_start();
}
