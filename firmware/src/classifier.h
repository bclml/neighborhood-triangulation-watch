// Classifier hooks: turn detector features into a sound type.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// This is where a trained model (e.g. Edge Impulse, exported as a C++
// library) plugs in. Today's built-in rules are deliberately cautious:
//   * Every bang is reported as "impulsive_bang" (unclassified). The server
//     still locates it. Telling a gunshot from a firework from a backfire
//     needs a trained model; guessing would put scary labels on the map.
//   * Sirens come from the siren detector.
//   * Vehicles and ambient sounds (exhaust, horns, trains, ...) need a
//     model too; classifier_ambient() is the hook and reports nothing yet.
// A model may only see the features below (or similar numbers computed in
// RAM). Never store or send audio, and never detect speech, voices or
// screams (project rule 1).
#pragma once
#include <stdbool.h>

#include "catalog.h"
#include "impulse.h"

typedef struct {
    ntw_type_t type;
    float confidence;
} ntw_class_t;

/** Label one bang. */
ntw_class_t classifier_impulse(const ntw_impulse_event_t *e);

/**
 * Continuous-sound hook, called every ~2 s with the window's level and the
 * siren detector's view (tonal fraction, pitch range). Return false when
 * nothing is recognised (the only answer until a model is added).
 */
bool classifier_ambient(float level_dbfs, float tonal_frac, float f_min, float f_max, ntw_class_t *out);
