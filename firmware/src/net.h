// Network: Wi-Fi station (and, later, the relay mesh).
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Wi-Fi credentials are never in this code or in ntwcfg: the neighbour's
// phone sends them over Bluetooth (ble_setup.c) and ESP-IDF stores them in
// the "nvs" partition. This module just connects with whatever is stored and
// keeps reconnecting with a growing delay (capped at 60 s).
//
// The relay mesh (ESP-Mesh-Lite, see wiki "Relay Mesh") is NOT implemented
// yet: nodes always report uplink "wifi". net_link() is where mesh state
// (parent node, hops, children) will come from.
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool up;
    const char *uplink;      // "wifi" or "relay"
    char parent_node[24];    // relay parent's node id ("" on direct Wi-Fi)
    int hops;
    int relay_children;
    int rssi;
} ntw_link_t;

/** Initialise netif + Wi-Fi (station). Must run before ble_setup_start(). */
void net_start(void);
bool net_is_up(void);
/** Block until connected or timeout. */
bool net_wait_up(uint32_t timeout_ms);
void net_link(ntw_link_t *out);
/** Has Wi-Fi been configured (by the app over Bluetooth)? */
bool net_has_credentials(void);
