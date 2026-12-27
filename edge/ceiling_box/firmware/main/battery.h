/* The battery's voltage. */
#pragma once

/* In mV, or -1 when it could not be read. Wi-Fi must be stopped: the pin is on ADC2,
 * which Wi-Fi takes for itself while it is started. Takes some 20 ms. */
int battery_read_mv(void);
