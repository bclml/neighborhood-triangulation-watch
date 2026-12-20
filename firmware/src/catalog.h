// Sound types the node can report.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Same keys, same order as server/app/catalog.py. When you add a type there,
// add it here too. The server tells the node which ones to report in every
// heartbeat (`enabled_types`); settings.c keeps that as a bit mask.
#pragma once
#include <stdint.h>

typedef enum {
    NTW_GUNSHOT, NTW_FIREWORK, NTW_BACKFIRE, NTW_FLASH_BANG, NTW_EXPLOSION, NTW_CRASH, NTW_IMPULSIVE_BANG,
    NTW_SIREN,
    NTW_LOUD_EXHAUST, NTW_TIRE_SQUEAL, NTW_CAR_HORN, NTW_CAR_ALARM, NTW_VEHICLE_PASSBY,
    NTW_CONSTRUCTION, NTW_DOG_BARK, NTW_THUNDER, NTW_TRAIN, NTW_AIRCRAFT, NTW_HELICOPTER,
    NTW_TYPE_COUNT
} ntw_type_t;

const char *ntw_type_key(ntw_type_t t);
/** Returns NTW_TYPE_COUNT for an unknown key. */
ntw_type_t ntw_type_from_key(const char *key);
