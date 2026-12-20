# Main component. dsp/ is plain C (also built on a PC by test/host/run.py).
idf_component_register(
    SRCS "main.c" "settings.c" "catalog.c" "net.c" "uplink.c" "gps_clock.c" "audio.c"
         "classifier.c" "ble_setup.c" "ota.c"
         "dsp/fft.c" "dsp/impulse.c" "dsp/siren.c"
    INCLUDE_DIRS "." "dsp"
    REQUIRES nvs_flash esp_wifi esp_netif esp_event esp_timer esp_http_client esp-tls
             app_update esp_driver_i2s esp_driver_uart esp_driver_gpio json mbedtls
             wifi_provisioning protocomm bt esp_app_format
)
