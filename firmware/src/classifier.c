// Built-in, cautious classifier rules. See classifier.h.
#include "classifier.h"

ntw_class_t classifier_impulse(const ntw_impulse_event_t *e)
{
    // Confidence that this was a real, sharp bang (not which kind): rises with
    // how far it stood out of the background. 15 dB -> 0.45, 40 dB+ -> 0.9.
    float c = 0.45f + 0.45f * (e->snr_db - 15.0f) / 25.0f;
    if (c < 0.45f) c = 0.45f;
    if (c > 0.9f) c = 0.9f;
    // A slow rise is less bang-like (door slam vs. gunshot both pass, a cough wouldn't trigger).
    if (e->rise_ms > 5.0f) c *= 0.8f;
    return (ntw_class_t){ .type = NTW_IMPULSIVE_BANG, .confidence = c };
}

bool classifier_ambient(float level_dbfs, float tonal_frac, float f_min, float f_max, ntw_class_t *out)
{
    (void)level_dbfs; (void)tonal_frac; (void)f_min; (void)f_max; (void)out;
    return false;   // plug a trained model in here
}
