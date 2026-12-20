// Node settings: identity from the flasher + config from the server.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Two NVS partitions (see partitions.csv):
//   * "ntwcfg" (namespace "ntw"): written ONCE by the browser flasher.
//     node_id, token, server_url, and `cfg`: the config JSON as it was at
//     flashing time. Read-only here.
//   * "nvs" (namespace "ntw_rt"): the newest config JSON from heartbeat
//     replies, and the owner's Bluetooth password. Wi-Fi credentials live in
//     this partition too (stored by ESP-IDF). Bluetooth "Reset" erases it.
// The config JSON has the shape of a heartbeat reply (wiki "Node Telemetry
// Protocol"): enabled_types, ble, relay, vpn. One parser handles both.
//
// All getters copy into a caller struct under a mutex, so any task may call them.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#include "catalog.h"
#include "esp_err.h"

typedef enum { NTW_WINDOW_OPEN = 0, NTW_WINDOW_MASTER = 1 } ntw_window_mode_t;

typedef struct {
    bool provisioned;              // ntwcfg present (flashed with the dashboard's Flash tab)
    char node_id[24];
    char token[64];
    char server_url[200];

    uint32_t enabled_mask;         // bit per ntw_type_t

    struct {
        char name[32];
        uint16_t window_s;
        ntw_window_mode_t window_mode;
        bool master_set;
        char master_salt_hex[65];
        uint32_t master_iter;
        char master_hash_hex[65];
        char default_password[24];
    } ble;

    struct {
        bool enabled, may_relay;
        char mesh_id[33];
        char mesh_key[65];
        uint8_t max_hops;
    } relay;

    struct {
        bool enabled;
        char address[48];
        char private_key[48];
        char server_public_key[48];
        char endpoint[128];
        char allowed_ips[64];
        uint16_t keepalive;
        char server_url[200];
    } vpn;
} ntw_settings_t;

/** Load identity (ntwcfg) and config (newest of nvs / ntwcfg). Call once after nvs_flash_init(). */
esp_err_t settings_init(void);

/** Copy of the current settings. */
void settings_get(ntw_settings_t *out);

bool settings_type_enabled(ntw_type_t t);

/**
 * Apply a config JSON (heartbeat reply). Saves it to nvs if anything changed.
 * Returns true when it changed (callers may then re-apply BLE/relay/VPN).
 */
bool settings_apply_json(const char *json);

/** The owner's Bluetooth password: their own if set, else the sticker code. */
void settings_owner_password(char *out, int len);
esp_err_t settings_set_owner_password(const char *pw);

/** Bluetooth "Reset": erase the runtime partition (Wi-Fi, owner password, newer config). Reboot afterwards. */
esp_err_t settings_factory_reset(void);
