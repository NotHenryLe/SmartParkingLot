#include "box_logic.h"

#include <inttypes.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

/* The bridge's sonar rule (box_bridge/sonar.py). */
#define MIN_SAMPLE_MM 50
#define MAX_SAMPLE_MM 4000
#define MIN_VALID_SAMPLES 3

/* Photos after a start, a raw change, a failed send or a want_photo. */
#define BURST 3
/* Saver mode: a photo at least this often. */
#define PHOTO_EVERY_MS 600000
#define BATTERY_EVERY_MS 1800000
#define BATTERY_LATEST_MS 2100000
#define CAMERA_FIRST_RETRY_MS 20000
#define CAMERA_RETRY_MS 60000
#define BACKOFF_MAX_S 30
/* 2^5 s is already past the longest wait. */
#define FAILS_MAX 5

box_params_t box_params_default(void)
{
    return (box_params_t){
        .mode = BOX_DEMO, .measure_ms = 2000, .report_ms = 10000, .threshold_mm = 2100};
}

static int clamp(int value, int low, int high)
{
    return value < low ? low : value > high ? high : value;
}

/* Compared as a double, so that only a value within the limits is converted. */
static void apply_period(int *ms, double seconds, int low, int high)
{
    if (!isfinite(seconds)) {
        return;
    }
    double value = seconds * 1000.0;
    *ms = value <= low ? low : value >= high ? high : (int)(value + 0.5);
}

void box_params_apply(box_params_t *p, box_mode_t mode, double measure_s, double report_s,
                      int threshold_mm)
{
    p->mode = mode;
    apply_period(&p->measure_ms, measure_s, 500, 10000);
    apply_period(&p->report_ms, report_s, 2000, 60000);
    p->threshold_mm = clamp(threshold_mm, 500, 3900);
}

int32_t box_echo_mm(int64_t echo_us)
{
    return (int32_t)((echo_us * 343 + 1000) / 2000);
}

int64_t box_turn_ms(double measure_in_ms, int64_t replied_ms, int period_ms)
{
    /* Written so that NAN fails it too. */
    if (!(measure_in_ms >= 0 && measure_in_ms <= 2.0 * period_ms)) {
        return -1;
    }
    return replied_ms + (int64_t)(measure_in_ms + 0.5);
}

int64_t box_next_start_ms(int64_t start_ms, int period_ms, int64_t turn_ms, int64_t now_ms)
{
    int64_t next_ms = turn_ms >= 0 ? turn_ms : start_ms + period_ms;
    if (next_ms < now_ms) {
        next_ms += (now_ms - next_ms + period_ms - 1) / period_ms * period_ms;
    }
    return next_ms;
}

static bool is_echo(int32_t mm)
{
    return mm >= MIN_SAMPLE_MM && mm <= MAX_SAMPLE_MM;
}

int box_median(const int32_t *mm, int n, int *valid)
{
    int count = 0;
    for (int i = 0; i < n; i++) {
        count += is_echo(mm[i]);
    }
    *valid = count;
    if (count < MIN_VALID_SAMPLES) {
        return -1;
    }
    /* The sample that would be at `middle` if they were sorted: no copy needed. */
    int middle = (count - 1) / 2;
    for (int i = 0; i < n; i++) {
        if (!is_echo(mm[i])) {
            continue;
        }
        int below = 0, same = 0;
        for (int j = 0; j < n; j++) {
            if (is_echo(mm[j])) {
                below += mm[j] < mm[i];
                same += mm[j] == mm[i];
            }
        }
        if (below <= middle && middle < below + same) {
            return (int)mm[i];
        }
    }
    return -1; /* not reached */
}

box_raw_t box_classify(int median_mm, int valid, int threshold_mm)
{
    if (valid < MIN_VALID_SAMPLES) {
        return BOX_RAW_NO_ECHO;
    }
    return median_mm < threshold_mm ? BOX_RAW_OCCUPIED : BOX_RAW_FREE;
}

box_action_t box_step(box_state_t *s, const box_params_t *p, int64_t now_ms, box_raw_t raw)
{
    /* The first measurement, or a change: noted even while waiting to try again. */
    if (raw != s->last_raw) {
        s->confirm_left = BURST;
        s->last_raw = raw;
    }
    if (now_ms < s->next_try_ms) {
        return (box_action_t){false, false};
    }
    /* The first step is always a photo, so both times are set before they are read. */
    bool photo = p->mode == BOX_DEMO || s->confirm_left > 0 ||
                 now_ms - s->last_photo_ms >= PHOTO_EVERY_MS;
    bool send = photo || now_ms - s->last_report_ms >= p->report_ms - p->measure_ms / 2;
    if (send) {
        s->last_report_ms = now_ms;
    }
    if (photo) {
        s->last_photo_ms = now_ms;
        if (s->confirm_left > 0) {
            s->confirm_left--;
        }
    }
    return (box_action_t){send, photo};
}

void box_sent(box_state_t *s, bool ok, bool want_photo, int64_t now_ms)
{
    if (!ok) {
        int wait_s = s->fails < FAILS_MAX ? 1 << s->fails : BACKOFF_MAX_S;
        s->next_try_ms = now_ms + (int64_t)wait_s * 1000;
        if (s->fails < FAILS_MAX) {
            s->fails++;
        }
        s->confirm_left = BURST;
        return;
    }
    s->fails = 0;
    if (want_photo && s->confirm_left == 0) {
        s->confirm_left = BURST;
    }
}

bool box_camera_due(const box_camera_t *c, int64_t now_ms)
{
    return now_ms >= c->next_try_ms;
}

void box_camera_tried(box_camera_t *c, bool ok, int64_t now_ms)
{
    if (!ok) {
        c->next_try_ms = now_ms + (c->failed ? CAMERA_RETRY_MS : CAMERA_FIRST_RETRY_MS);
    }
    c->failed = !ok;
}

bool box_battery_due(const box_state_t *s, int64_t since_ms)
{
    return since_ms >= (s->confirm_left > 0 ? BATTERY_LATEST_MS : BATTERY_EVERY_MS);
}

typedef struct {
    char *buf;
    size_t cap, len;
    bool full;
} out_t;

__attribute__((format(printf, 2, 3))) static void put(out_t *out, const char *format, ...)
{
    if (out->full) {
        return;
    }
    size_t room = out->cap - out->len;
    va_list args;
    va_start(args, format);
    int n = vsnprintf(out->buf + out->len, room, format, args);
    va_end(args);
    if (n < 0 || (size_t)n >= room) {
        out->full = true;
        return;
    }
    out->len += (size_t)n;
}

static void put_part(out_t *out, const char *boundary, const char *name)
{
    put(out, "--%s\r\nContent-Disposition: form-data; name=\"%s\"", boundary, name);
}

static void put_field(out_t *out, const char *boundary, const char *name, const char *value)
{
    put_part(out, boundary, name);
    put(out, "\r\n\r\n%s\r\n", value);
}

/* No 64-bit formats: newlib's "nano" printf does not have them. */
static void put_count(out_t *out, const char *boundary, const char *name, uint32_t value)
{
    put_part(out, boundary, name);
    put(out, "\r\n\r\n%" PRIu32 "\r\n", value);
}

static void put_int(out_t *out, const char *boundary, const char *name, int value)
{
    put_part(out, boundary, name);
    put(out, "\r\n\r\n%d\r\n", value);
}

static bool is_safe(const char *text)
{
    return strpbrk(text, "\r\n\"") == NULL;
}

int box_multipart_head(char *buf, size_t cap, const char *boundary, const box_report_t *r,
                       bool photo)
{
    if (!is_safe(boundary) || !is_safe(r->box_id) || !is_safe(r->fw_version)) {
        return -1;
    }
    out_t out = {.buf = buf, .cap = cap};
    put_field(&out, boundary, "box_id", r->box_id);
    put_count(&out, boundary, "seq", r->seq);
    put_field(&out, boundary, "mode", r->mode == BOX_SAVER ? "saver" : "demo");

    put_part(&out, boundary, "samples_mm");
    put(&out, "\r\n\r\n[");
    for (int i = 0; i < r->n_samples; i++) {
        const char *comma = i ? "," : "";
        if (r->samples_mm[i] < 0) {
            put(&out, "%snull", comma);
        } else {
            put(&out, "%s%" PRId32, comma, r->samples_mm[i]);
        }
    }
    put(&out, "]\r\n");

    if (r->battery_mv >= 0) {
        put_int(&out, boundary, "battery_mv", r->battery_mv);
    }
    put_int(&out, boundary, "rssi", r->rssi);
    put_count(&out, boundary, "uptime_s", r->uptime_s);
    put_field(&out, boundary, "fw_version", r->fw_version);

    if (photo) {
        put_part(&out, boundary, "photo");
        put(&out, "; filename=\"box.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n");
    } else {
        put(&out, "--%s--\r\n", boundary);
    }
    return out.full ? -1 : (int)out.len;
}
