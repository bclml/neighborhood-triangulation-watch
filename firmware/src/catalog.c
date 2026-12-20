// Sound type keys. See catalog.h.
#include "catalog.h"

#include <string.h>

static const char *const KEYS[NTW_TYPE_COUNT] = {
    "gunshot", "firework", "backfire", "flash_bang", "explosion", "crash", "impulsive_bang",
    "siren",
    "loud_exhaust", "tire_squeal", "car_horn", "car_alarm", "vehicle_passby",
    "construction", "dog_bark", "thunder", "train", "aircraft", "helicopter",
};

const char *ntw_type_key(ntw_type_t t) { return t < NTW_TYPE_COUNT ? KEYS[t] : "impulsive_bang"; }

ntw_type_t ntw_type_from_key(const char *key)
{
    for (int i = 0; i < NTW_TYPE_COUNT; i++)
        if (strcmp(KEYS[i], key) == 0) return (ntw_type_t)i;
    return NTW_TYPE_COUNT;
}
