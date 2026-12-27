/* Wi-Fi and the reports to the bridge. All calls from one task. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "box_logic.h"

typedef struct {
    box_mode_t mode;
    double measure_s, report_s; /* NAN when missing */
    double measure_in_ms;       /* from the reply to this box's turn; NAN when missing */
    int threshold_mm;
    bool want_photo;
} box_reply_t;

/* Starts Wi-Fi and returns at once. It connects, and reconnects for as long as it
 * takes, on its own. */
void net_start(box_mode_t mode);

/* Until the next net_start. When it returns, Wi-Fi has let go of ADC2. */
void net_stop(void);

/* demo keeps the radio on, saver sleeps between the access point's beacons. */
void net_set_mode(box_mode_t mode);

/* Of the access point, in dBm; 0 when there is none. */
int net_rssi(void);

/* Whether a report can go out at all: ask before taking a photo for it. Logs what is
 * missing, once each time that changes. */
bool net_ready(void);

/* Sends one report, with the photo unless jpeg is NULL. True for a 200 with a
 * readable reply. The caller fills `reply` with the values that hold now: only those
 * that the bridge sent, and that make sense, are replaced. False at once when
 * net_ready would say no. */
bool net_post(const box_report_t *report, const uint8_t *jpeg, size_t len, box_reply_t *reply);
