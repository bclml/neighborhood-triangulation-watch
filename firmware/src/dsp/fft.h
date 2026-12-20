// Small in-place radix-2 FFT (float).
//
// NOTE FOR CONTRIBUTORS
// ---------------------
// Plain C with no ESP-IDF dependency, so the detectors can be unit-tested on
// a PC (firmware/test/host). On the ESP32-S3 a 512-point FFT takes well under
// a millisecond, far less than the 32 ms hop of the siren detector, so the
// esp-dsp library isn't needed.
#pragma once
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define NTW_FFT_MAX 1024

/** Forward FFT of n complex values (re/im interleaved: re0, im0, re1, im1, ...). n: power of 2, <= NTW_FFT_MAX. */
void ntw_fft(float *data, size_t n);

#ifdef __cplusplus
}
#endif
