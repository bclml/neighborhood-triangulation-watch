// Microphone capture and the detector pipeline.
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Wiring (verified): INMP441 WS -> GPIO4, SCK -> GPIO5, SD -> GPIO6,
// L/R -> GND (left channel), VDD -> 3V3 only (5 V destroys it).
//
// Data flow (all in RAM, overwritten continuously; nothing is stored or sent):
//   I2S DMA (48 kHz, 5 ms buffers)
//     -> every buffer gets a timestamp from the DMA interrupt; a smoothed
//        line through those stamps maps sample number -> local microseconds
//     -> impulse detector at 48 kHz (bang onsets, ~21 us per sample)
//     -> low-pass + decimate to 8 kHz -> siren detector (2 s windows)
//     -> classifier hooks -> times converted to UTC (gps_clock) -> uplink
// Levels: the INMP441 reads -26 dBFS at 94 dB SPL, so dB SPL ~= dBFS + 120.
#pragma once

void audio_start(void);
