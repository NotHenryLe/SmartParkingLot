/* The box's decisions: what an echo means, when to report, when to add a photo and
 * what the report looks like. Plain C11 with no ESP-IDF, so that the PC can test it
 * (../../host_test). tools/fake_box.py in the bridge decides the same way.
 *
 * One measurement:
 *     median = box_median(samples, n, &valid);
 *     raw    = box_classify(median, valid, params.threshold_mm);
 *     action = box_step(&state, &params, now_ms, raw);
 *     if (action.send) {
 *         take the photo if action.photo, send (without it if the camera fails), then
 *         box_sent(&state, ok, want_photo, now_ms);
 *         if (ok) box_params_apply(&params, ...the reply...);
 *     }
 *
 * A failed camera does not hold back the report: it goes without a photo. That
 * step has still used one photo of the burst and restarted the 600 s timer. When the
 * camera is tried again is box_camera_due's decision, not box_step's.
 *
 * now_ms is any monotonic clock that keeps counting while the box sleeps, and
 * `state` and `params` must be kept over the sleep too. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* BOX_RAW_NONE is "not measured yet"; box_classify never returns it and box_step
 * must not be given it. */
typedef enum { BOX_RAW_NONE, BOX_RAW_FREE, BOX_RAW_OCCUPIED, BOX_RAW_NO_ECHO } box_raw_t;
typedef enum { BOX_DEMO, BOX_SAVER } box_mode_t;

typedef struct {
    box_mode_t mode;
    int measure_ms, report_ms, threshold_mm;
} box_params_t;

/* All zeros is a box that has just started: box_state_t state = {0}; */
typedef struct {
    box_raw_t last_raw;
    int confirm_left; /* photos still to send of the burst of three */
    int fails;        /* failed sends in a row; counts no further than the longest wait */
    int64_t last_report_ms, last_photo_ms, next_try_ms;
} box_state_t;

typedef struct {
    bool send, photo;
} box_action_t;

/* All zeros is a camera that has not failed: box_camera_t camera = {0}; */
typedef struct {
    bool failed; /* the last try gave no photo */
    int64_t next_try_ms;
} box_camera_t;

typedef struct {
    const char *box_id, *fw_version;
    uint32_t seq, uptime_s;
    box_mode_t mode;
    const int32_t *samples_mm; /* negative for no echo */
    int n_samples;             /* the bridge takes 1 to 20 */
    int battery_mv;            /* negative when unknown */
    int rssi;
} box_report_t;

/* demo, a measurement every 2 s, a report every 10 s, 2100 mm. */
box_params_t box_params_default(void);

/* The bridge's reply, held within 0.5-10 s, 2-60 s and 500-3900 mm. A period that
 * is not a finite number is ignored. */
void box_params_apply(box_params_t *p, box_mode_t mode, double measure_s, double report_s,
                      int threshold_mm);

/* How far away the echo's surface is: the echo lasts for the way there and back, at
 * 343 m/s. */
int32_t box_echo_mm(int64_t echo_us);

/* Neighbouring boxes hear each other's pings, so they take turns, which the bridge
 * gives out: a reply says in how many ms this box's comes. This is when, on the box's
 * clock, for a reply that came at `replied_ms`; -1 for a number that is missing (NAN)
 * or more than two periods off. */
int64_t box_turn_ms(double measure_in_ms, int64_t replied_ms, int period_ms);

/* When the next measurement starts: at `turn_ms`, or without one (-1) a period after
 * the last start, whatever the work in between took. When that has passed it is as many
 * whole periods later as it takes: the box keeps to its turn, and lost measurements are
 * not made up for. */
int64_t box_next_start_ms(int64_t start_ms, int period_ms, int64_t turn_ms, int64_t now_ms);

/* The lower median of the samples within 50-4000 mm, or -1 (no echo) when there
 * are fewer than three. `valid` gets how many there are. */
int box_median(const int32_t *mm, int n, int *valid);

/* Below the threshold is occupied; fewer than three valid samples is no echo. */
box_raw_t box_classify(int median_mm, int valid, int threshold_mm);

/* After a measurement: whether to send a report now, and with a photo. A report is due
 * at the measurement nearest to its time: turns move the measurements by some ms, and
 * one that came 9.998 s after the last report must not leave it to the next. */
box_action_t box_step(box_state_t *s, const box_params_t *p, int64_t now_ms, box_raw_t raw);

/* After the send box_step asked for. `ok` is false for anything but a 200 with a
 * readable reply; `want_photo` is the reply's and is ignored when not ok. Pass the
 * now_ms that box_step was given. */
void box_sent(box_state_t *s, bool ok, bool want_photo, int64_t now_ms);

/* Whether to try for a photo now. A camera that fails can hold a loop up for many
 * seconds, and the distances must not wait for it every time. */
bool box_camera_due(const box_camera_t *c, int64_t now_ms);

/* After a try: `ok` says that it gave a photo. After a first failure the next try is
 * due 20 s after this one: the bridge gives the camera up after 30 s without a photo,
 * and one bad photo should not get that far. After each further failure in a row it is
 * 60 s. Pass the now_ms that box_camera_due was given. */
void box_camera_tried(box_camera_t *c, bool ok, int64_t now_ms);

/* After a send: whether to read the battery now, `since_ms` after the last time. That
 * takes Wi-Fi down for a few seconds, so it waits for the end of a burst; but not for
 * ever, as a box whose reports fail is always in one. */
bool box_battery_due(const box_state_t *s, int64_t since_ms);

/* The multipart/form-data body of a report, without the outer headers. Writes a
 * NUL-terminated string into buf and returns its length, or -1 when it does not fit
 * in cap or a text holds CR, LF or a double quote. 2048 bytes are enough for 20
 * samples, a 64-character fw_version and a short box_id.
 *
 * `photo` says that a JPEG is really there, not that action.photo asked for one.
 * With photo false this is the whole body. With photo true it ends where the JPEG
 * starts: send it, the JPEG bytes, then "\r\n--<boundary>--\r\n", so that
 * Content-Length = the returned length + the JPEG's + strlen(boundary) + 8.
 * The request's Content-Type is "multipart/form-data; boundary=<boundary>". */
int box_multipart_head(char *buf, size_t cap, const char *boundary, const box_report_t *r,
                       bool photo);
