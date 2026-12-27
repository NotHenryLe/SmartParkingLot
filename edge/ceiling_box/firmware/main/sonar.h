/* The HC-SR04P ultrasonic sensor. */
#pragma once

#include <stdint.h>

/* Once, before the first sample. */
void sonar_init(void);

/* n pings, 60 ms apart: the distances in mm, -1 for no echo. Call it from core 1:
 * it watches the echo by polling, and Wi-Fi keeps core 0 busy. */
void sonar_sample(int32_t *mm, int n);
