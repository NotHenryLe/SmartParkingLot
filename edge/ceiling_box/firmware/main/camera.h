/* The OV2640: VGA, grey, JPEG. All calls from one task. */
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

/* Switches the camera off until camera_on. Once at boot: without a network the first
 * photo may be days away, and nothing else would switch it off. */
void camera_power_down(void);

/* Powers the camera up, if it is off, and lets its exposure settle: about a second.
 * While it is on the chip neither sleeps nor changes its clocks, because the camera's
 * clock is made from them. After an error it is off. */
esp_err_t camera_on(void);

/* A photo taken after this call. It is valid until camera_release, camera_off or the
 * next camera_shot. */
esp_err_t camera_shot(const uint8_t **jpeg, size_t *len);

void camera_release(void);

/* Powers the camera down and lets the chip sleep again. Does nothing if it is off. */
void camera_off(void);
