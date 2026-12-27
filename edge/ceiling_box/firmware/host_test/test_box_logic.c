/* The box's decisions, tested on the PC. Run from the firmware directory: the
 * fixtures are found from there. With --write it writes the two multipart
 * fixtures instead of comparing them; the bridge's tests post them to its app. */
#undef NDEBUG
#include <assert.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "box_logic.h"

#define SEND_PHOTO true, true
#define SEND true, false
#define NOTHING false, false

/* Variadic, so that SEND_PHOTO and its kin expand into two arguments. */
#define EXPECT(...) expect(__LINE__, __VA_ARGS__)

static void expect(int line, box_action_t got, bool send, bool photo)
{
    if (got.send != send || got.photo != photo) {
        fprintf(stderr, "%s:%d: got {%d,%d}, expected {%d,%d}\n", __FILE__, line, got.send,
                got.photo, send, photo);
        exit(1);
    }
}

/* One measurement whose report, if any, gets through. */
static box_action_t step(box_state_t *s, const box_params_t *p, int64_t now, box_raw_t raw,
                         bool want_photo)
{
    box_action_t action = box_step(s, p, now, raw);
    if (action.send) {
        box_sent(s, true, want_photo, now);
    }
    return action;
}

static box_params_t params(box_mode_t mode)
{
    box_params_t p = box_params_default();
    p.mode = mode;
    return p;
}

/* A box past its start-up burst, whose last report went out at start + 4 s. */
static box_state_t settled_at(const box_params_t *p, int64_t start)
{
    box_state_t s = {0};
    for (int64_t now = 0; now <= 4000; now += 2000) {
        step(&s, p, start + now, BOX_RAW_FREE, false);
    }
    return s;
}

static box_state_t settled(const box_params_t *p)
{
    return settled_at(p, 0);
}

/* Clocks: just started, about to pass 2^31 ms and 2^32 ms, and far beyond. */
static const int64_t STARTS[] = {0, (INT64_C(1) << 31) - 300000, (INT64_C(1) << 32) - 300000,
                                 INT64_C(1) << 40};
#define N_STARTS (sizeof STARTS / sizeof STARTS[0])

/* Three photos from `start`, then nothing. */
static void expect_burst(box_state_t *s, const box_params_t *p, int64_t start, box_raw_t raw)
{
    for (int i = 0; i < 3; i++) {
        EXPECT(step(s, p, start + 2000 * i, raw, false), SEND_PHOTO);
    }
    EXPECT(step(s, p, start + 6000, raw, false), NOTHING);
}

static void test_median_and_class(void)
{
    static const struct {
        int32_t mm[5];
        int n;
        box_raw_t raw;
        int median;
    } cases[] = {
        {{2600, 2598, 2601, 2599, 2600}, 5, BOX_RAW_FREE, 2600},
        {{1150, 1148, 1152, 1150, 1149}, 5, BOX_RAW_OCCUPIED, 1150},
        {{1150, -1, 1152, -1, 1149}, 5, BOX_RAW_OCCUPIED, 1150},
        {{1150, -1, 1152, -1, -1}, 5, BOX_RAW_NO_ECHO, -1},
        {{-1, -1, -1, -1, -1}, 5, BOX_RAW_NO_ECHO, -1},
        {{10, 4500, 2600, 2600, 2600}, 5, BOX_RAW_FREE, 2600},
        {{2100, 2100, 2100, 2100, 2100}, 5, BOX_RAW_FREE, 2100},
        {{50, 50, 50}, 3, BOX_RAW_OCCUPIED, 50},
        {{4000, 4000, 4000}, 3, BOX_RAW_FREE, 4000},
        {{49, 4001, 2600, 2600}, 4, BOX_RAW_NO_ECHO, -1},
        {{2000, 2099, 2101, 2200}, 4, BOX_RAW_OCCUPIED, 2099},
    };
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        int32_t mm[5];
        memcpy(mm, cases[i].mm, sizeof mm);
        int valid = -7;
        int median = box_median(mm, cases[i].n, &valid);
        box_raw_t raw = box_classify(median, valid, 2100);
        if (median != cases[i].median || raw != cases[i].raw) {
            fprintf(stderr, "%s:%d: case %zu: median %d, raw %d\n", __FILE__, __LINE__, i, median,
                    (int)raw);
            exit(1);
        }
        assert(memcmp(mm, cases[i].mm, sizeof mm) == 0);
    }
    /* The threshold is the caller's, not the default. */
    assert(box_classify(1499, 5, 1500) == BOX_RAW_OCCUPIED);
    assert(box_classify(1500, 5, 1500) == BOX_RAW_FREE);
    assert(box_classify(2999, 5, 3000) == BOX_RAW_OCCUPIED);
    assert(box_classify(3000, 5, 3000) == BOX_RAW_FREE);

    int valid = -7;
    assert(box_median((const int32_t[]){1150, -1, 1152}, 3, &valid) == -1 && valid == 2);
    assert(box_median(NULL, 0, &valid) == -1 && valid == 0);
}

static void test_demo(void)
{
    box_params_t p = box_params_default();
    assert(p.mode == BOX_DEMO && p.measure_ms == 2000 && p.report_ms == 10000 &&
           p.threshold_mm == 2100);
    box_state_t s = {0};
    for (int64_t now = 0; now < 20000; now += 2000) {
        EXPECT(step(&s, &p, now, BOX_RAW_FREE, false), SEND_PHOTO);
    }
}

static void test_saver_start(void)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = {0};
    expect_burst(&s, &p, 0, BOX_RAW_FREE);
}

static void saver_standing(int64_t start)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled_at(&p, start);
    for (int64_t now = 6000; now < 700000; now += 2000) {
        box_action_t action = step(&s, &p, start + now, BOX_RAW_FREE, false);
        /* Every 10 s from the last report; a photo 600 s after the one at 4 s,
         * and the 10 s are counted from it too. */
        bool send = (now - 4000) % 10000 == 0;
        expect(__LINE__, action, send, now == 604000);
    }
}

static void test_saver_standing(void)
{
    for (size_t i = 0; i < N_STARTS; i++) {
        saver_standing(STARTS[i]);
    }
    /* A step 2^32 ms after the last photo is long overdue, not 2 s after it. */
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled(&p);
    EXPECT(step(&s, &p, 4000 + (INT64_C(1) << 32) + 2000, BOX_RAW_FREE, false), SEND_PHOTO);
}

static void test_report_period(void)
{
    box_params_t p = params(BOX_SAVER);
    p.report_ms = 4000;
    box_state_t s = settled(&p);
    for (int64_t now = 6000; now < 30000; now += 2000) {
        expect(__LINE__, step(&s, &p, now, BOX_RAW_FREE, false), now % 4000 == 0, false);
    }
}

static void test_mode_switch(void)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled(&p);
    EXPECT(step(&s, &p, 6000, BOX_RAW_FREE, false), NOTHING);
    p.mode = BOX_DEMO;
    EXPECT(step(&s, &p, 8000, BOX_RAW_FREE, false), SEND_PHOTO);
    EXPECT(step(&s, &p, 10000, BOX_RAW_FREE, false), SEND_PHOTO);
    /* Back: no burst is left over, and both periods count from demo's last send. */
    p.mode = BOX_SAVER;
    for (int64_t now = 12000; now <= 610000; now += 2000) {
        box_action_t action = step(&s, &p, now, BOX_RAW_FREE, false);
        expect(__LINE__, action, now % 10000 == 0, now == 610000);
    }

    /* Demo's photos are the burst's: one left after two of them. */
    p.mode = BOX_DEMO;
    box_state_t fresh = {0};
    EXPECT(step(&fresh, &p, 0, BOX_RAW_FREE, false), SEND_PHOTO);
    EXPECT(step(&fresh, &p, 2000, BOX_RAW_FREE, false), SEND_PHOTO);
    p.mode = BOX_SAVER;
    EXPECT(step(&fresh, &p, 4000, BOX_RAW_FREE, false), SEND_PHOTO);
    EXPECT(step(&fresh, &p, 6000, BOX_RAW_FREE, false), NOTHING);
}

static void test_saver_change(void)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled(&p);
    expect_burst(&s, &p, 6000, BOX_RAW_OCCUPIED);
    expect_burst(&s, &p, 14000, BOX_RAW_NO_ECHO);
    expect_burst(&s, &p, 22000, BOX_RAW_FREE);
}

static void back_off(int64_t start)
{
    box_params_t p = params(BOX_DEMO);
    box_state_t s = settled_at(&p, start);
    static const int gaps[] = {1, 2, 4, 8, 16, 30, 30};
    int64_t now = start + 6000;
    EXPECT(box_step(&s, &p, now, BOX_RAW_FREE), SEND_PHOTO);
    box_sent(&s, false, false, now);
    for (size_t i = 0; i < sizeof gaps / sizeof gaps[0]; i++) {
        for (int wait = 1; wait < gaps[i]; wait++) {
            EXPECT(box_step(&s, &p, now + 1000 * wait, BOX_RAW_FREE), NOTHING);
        }
        EXPECT(box_step(&s, &p, now + 1000 * gaps[i] - 1, BOX_RAW_FREE), NOTHING);
        now += 1000 * gaps[i];
        EXPECT(box_step(&s, &p, now, BOX_RAW_FREE), SEND_PHOTO);
        box_sent(&s, false, false, now);
    }
    /* Days of failures: the wait is right after each one. */
    s = settled_at(&p, start);
    for (int i = 0; i < 100000; i++) {
        box_sent(&s, false, false, now);
        int64_t wait = i < 5 ? 1000 << i : 30000;
        box_state_t probe = s;
        EXPECT(box_step(&probe, &p, now + wait - 1, BOX_RAW_FREE), NOTHING);
        EXPECT(box_step(&probe, &p, now + wait, BOX_RAW_FREE), SEND_PHOTO);
    }
    /* A success starts the back-off again from 1 s. */
    box_sent(&s, true, false, now + 30000);
    box_sent(&s, false, false, now + 40000);
    EXPECT(box_step(&s, &p, now + 40999, BOX_RAW_FREE), NOTHING);
    EXPECT(box_step(&s, &p, now + 41000, BOX_RAW_FREE), SEND_PHOTO);
}

static void test_back_off(void)
{
    for (size_t i = 0; i < N_STARTS; i++) {
        back_off(STARTS[i]);
    }
}

static void test_photos_after_a_failure(void)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled(&p);
    EXPECT(box_step(&s, &p, 14000, BOX_RAW_FREE), SEND);
    box_sent(&s, false, false, 14000);
    expect_burst(&s, &p, 16000, BOX_RAW_FREE);
}

static void test_change_during_back_off(void)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled(&p);
    for (int i = 0; i < 6; i++) {
        box_sent(&s, false, false, 14000); /* nothing until 44 s */
    }
    EXPECT(box_step(&s, &p, 16000, BOX_RAW_OCCUPIED), NOTHING);
    EXPECT(box_step(&s, &p, 42000, BOX_RAW_OCCUPIED), NOTHING);
    expect_burst(&s, &p, 44000, BOX_RAW_OCCUPIED);
}

static void test_want_photo(void)
{
    box_params_t p = params(BOX_SAVER);
    box_state_t s = settled(&p);
    EXPECT(step(&s, &p, 14000, BOX_RAW_FREE, true), SEND);
    EXPECT(step(&s, &p, 16000, BOX_RAW_FREE, true), SEND_PHOTO);
    EXPECT(step(&s, &p, 18000, BOX_RAW_FREE, true), SEND_PHOTO);
    /* Asked twice inside the burst: no longer than three. */
    EXPECT(step(&s, &p, 20000, BOX_RAW_FREE, false), SEND_PHOTO);
    EXPECT(step(&s, &p, 22000, BOX_RAW_FREE, false), NOTHING);

    /* Asked in the reply to a burst's last photo: another three. */
    s = settled(&p);
    EXPECT(step(&s, &p, 6000, BOX_RAW_OCCUPIED, false), SEND_PHOTO);
    EXPECT(step(&s, &p, 8000, BOX_RAW_OCCUPIED, false), SEND_PHOTO);
    EXPECT(step(&s, &p, 10000, BOX_RAW_OCCUPIED, true), SEND_PHOTO);
    expect_burst(&s, &p, 12000, BOX_RAW_OCCUPIED);
}

static void test_params(void)
{
    box_params_t p = box_params_default();
    box_params_apply(&p, BOX_SAVER, 0, 0, 0);
    assert(p.mode == BOX_SAVER && p.measure_ms == 500 && p.report_ms == 2000 &&
           p.threshold_mm == 500);
    box_params_apply(&p, BOX_DEMO, 999, 999, 99999);
    assert(p.mode == BOX_DEMO && p.measure_ms == 10000 && p.report_ms == 60000 &&
           p.threshold_mm == 3900);
    box_params_apply(&p, BOX_DEMO, 0.1, 0.1, INT_MIN);
    assert(p.measure_ms == 500 && p.report_ms == 2000 && p.threshold_mm == 500);
    box_params_apply(&p, BOX_DEMO, 1e308, 1e308, INT_MAX);
    assert(p.measure_ms == 10000 && p.report_ms == 60000 && p.threshold_mm == 3900);
    box_params_apply(&p, BOX_DEMO, -1e308, -1e308, 2100);
    assert(p.measure_ms == 500 && p.report_ms == 2000 && p.threshold_mm == 2100);
    box_params_apply(&p, BOX_DEMO, 2.3, 7.5, 2100);
    assert(p.measure_ms == 2300 && p.report_ms == 7500);
    static const double not_numbers[] = {NAN, INFINITY, -INFINITY};
    for (int i = 0; i < 3; i++) {
        box_params_apply(&p, BOX_DEMO, not_numbers[i], not_numbers[i], 2100);
        assert(p.measure_ms == 2300 && p.report_ms == 7500);
    }
}

#define BOUNDARY "spl-box-fixture"
static const char TAIL[] = "\r\n--" BOUNDARY "--\r\n";
static const char JPEG[] = "\xff\xd8photo\xff\xd9"; /* stands in for the camera's */
static const int32_t SAMPLES[] = {2600, -1, 2598, 2601, 2599};

static box_report_t a_report(void)
{
    return (box_report_t){.box_id = "box-1", .fw_version = "box-0.1", .seq = 7, .uptime_s = 120,
                          .mode = BOX_DEMO, .samples_mm = SAMPLES, .n_samples = 5,
                          .battery_mv = 3900, .rssi = -61};
}

static void fixture(const char *path, const box_report_t *r, bool photo, bool write)
{
    char body[2048], saved[2048];
    int head = box_multipart_head(body, sizeof body, BOUNDARY, r, photo);
    assert(head > 0 && (size_t)head == strlen(body));
    size_t len = (size_t)head;
    if (photo) {
        memcpy(body + len, JPEG, strlen(JPEG));
        len += strlen(JPEG);
        memcpy(body + len, TAIL, strlen(TAIL));
        len += strlen(TAIL);
    }
    FILE *file = fopen(path, write ? "wb" : "rb");
    if (file == NULL) {
        perror(path);
        exit(1);
    }
    if (write) {
        assert(fwrite(body, 1, len, file) == len);
    } else {
        size_t got = fread(saved, 1, sizeof saved, file);
        if (got != len || memcmp(saved, body, len) != 0) {
            fprintf(stderr, "%s:%d: %s differs; rewrite it with --write\n", __FILE__, __LINE__,
                    path);
            exit(1);
        }
    }
    assert(fclose(file) == 0);
}

static void test_multipart(bool write)
{
    box_report_t r = a_report();
    fixture("host_test/fixtures/report_photo.multipart", &r, true, write);
    r.mode = BOX_SAVER;
    r.battery_mv = -1;
    fixture("host_test/fixtures/report.multipart", &r, false, write);

    char body[2048];
    assert(box_multipart_head(body, sizeof body, BOUNDARY, &r, false) > 0);
    assert(strstr(body, "name=\"samples_mm\"\r\n\r\n[2600,null,2598,2601,2599]\r\n"));
    assert(strstr(body, "name=\"mode\"\r\n\r\nsaver\r\n"));
    assert(!strstr(body, "battery_mv") && !strstr(body, "photo"));
    assert(strcmp(body + strlen(body) - strlen(TAIL), TAIL) == 0);

    /* Every buffer too small is refused; its exact size lets ASan see a byte
     * written past it. */
    r = a_report();
    for (int photo = 0; photo < 2; photo++) {
        int len = box_multipart_head(body, sizeof body, BOUNDARY, &r, photo);
        assert(len > 0);
        for (size_t cap = 0; cap <= (size_t)len + 1; cap++) {
            char *small = malloc(cap ? cap : 1);
            assert(small);
            int got = box_multipart_head(small, cap, BOUNDARY, &r, photo);
            assert(got == (cap > (size_t)len ? len : -1));
            free(small);
        }
    }

    /* A value that would break out of its part. */
    static const char *const bad[] = {"a\rb", "a\nb", "a\"b"};
    for (int i = 0; i < 3; i++) {
        box_report_t broken = a_report();
        broken.box_id = bad[i];
        assert(box_multipart_head(body, sizeof body, BOUNDARY, &broken, false) == -1);
        broken = a_report();
        broken.fw_version = bad[i];
        assert(box_multipart_head(body, sizeof body, BOUNDARY, &broken, false) == -1);
        broken = a_report();
        assert(box_multipart_head(body, sizeof body, bad[i], &broken, false) == -1);
    }

    /* The largest report fits in 2048 bytes, with the longest boundary allowed. */
    int32_t many[20];
    for (int i = 0; i < 20; i++) {
        many[i] = INT32_MAX;
    }
    char long_text[71];
    memset(long_text, 'x', 70);
    long_text[70] = '\0';
    r = a_report();
    r.seq = r.uptime_s = UINT32_MAX;
    r.battery_mv = r.rssi = INT_MAX;
    r.fw_version = long_text + 6; /* 64, the bridge's limit */
    r.samples_mm = many;
    r.n_samples = 20;
    assert(box_multipart_head(body, sizeof body, long_text, &r, true) > 0);
    assert(strstr(body, "4294967295"));
}

static void test_echo_distance(void)
{
    assert(box_echo_mm(0) == 0);
    assert(box_echo_mm(5831) == 1000);  /* 2 m there and back at 343 m/s */
    assert(box_echo_mm(15160) == 2600); /* the floor */
    assert(box_echo_mm(23324) == 4000);
    assert(box_echo_mm(25000) == 4288); /* the time-out is past what box_median takes */
}

static void test_next_start(void)
{
    /* Without a turn: one period after the last start, however long the work took. */
    assert(box_next_start_ms(10000, 2000, -1, 10300) == 12000);
    assert(box_next_start_ms(10000, 2000, -1, 11999) == 12000);
    assert(box_next_start_ms(10000, 2000, -1, 12000) == 12000);
    /* Late: the next of its own times. At once would be into a neighbour's turn. */
    assert(box_next_start_ms(10000, 2000, -1, 12001) == 14000);
    assert(box_next_start_ms(10000, 2000, -1, 17500) == 18000);
    assert(box_next_start_ms(10000, 2000, -1, 18000) == 18000);
    assert(box_next_start_ms(INT64_C(1) << 40, 500, -1, 0) == (INT64_C(1) << 40) + 500);
}

static void test_next_start_in_turn(void)
{
    /* Its turn, whenever it measured last. */
    assert(box_next_start_ms(10000, 2000, 10900, 10400) == 10900);
    assert(box_next_start_ms(10000, 2000, 12333, 10400) == 12333);
    /* It passed while the battery was read: the same turn, a period or two on. */
    assert(box_next_start_ms(10000, 2000, 11333, 11334) == 13333);
    assert(box_next_start_ms(10000, 2000, 11333, 15400) == 17333);
    /* And without a further reply it stays there. */
    assert(box_next_start_ms(13333, 2000, -1, 13700) == 15333);
}

static void test_turn(void)
{
    assert(box_turn_ms(667, 10400, 2000) == 11067);
    assert(box_turn_ms(0, 10400, 2000) == 10400);
    assert(box_turn_ms(2049.6, 10400, 2000) == 12450);
    assert(box_turn_ms(4000, 10400, 2000) == 14400);
    /* A bridge that gives none, or nonsense: the box goes on by itself. */
    assert(box_turn_ms(NAN, 10400, 2000) == -1);
    assert(box_turn_ms(INFINITY, 10400, 2000) == -1);
    assert(box_turn_ms(-1, 10400, 2000) == -1);
    assert(box_turn_ms(4001, 10400, 2000) == -1);
    assert(box_turn_ms(1e300, 10400, 2000) == -1);
}

/* The turn is counted from the reply, so the starts are never 2000 ms apart to the ms.
 * A report that missed its 10 s by one of them would come 2 s late. */
static void test_turns_do_not_put_off_a_report(void)
{
    static const int early[] = {0, 3, -4, 7, -2, 5};
    box_params_t p = params(BOX_SAVER);
    box_state_t s = {0};
    int64_t start = 1000, last = 0;
    int reports = 0;
    for (int i = 0; i < 300; i++) {
        box_action_t action = box_step(&s, &p, start, BOX_RAW_FREE);
        if (action.send) {
            box_sent(&s, true, false, start);
            if (reports >= 3) {
                assert(start - last > 9950 && start - last < 10050);
            }
            reports++;
            last = start;
        }
        int64_t turn = action.send ? start + 2000 - early[i % 6] : -1;
        start = box_next_start_ms(start, p.measure_ms, turn, start + 300);
    }
    assert(reports == 3 + 59); /* three at the start, then every fifth */
}

static void test_battery_due(void)
{
    box_state_t s = {0};
    assert(!box_battery_due(&s, 1799999));
    assert(box_battery_due(&s, 1800000));
    /* Not in the middle of a burst, unless there is no end to it. */
    s.confirm_left = 1;
    assert(!box_battery_due(&s, 1800000));
    assert(!box_battery_due(&s, 2099999));
    assert(box_battery_due(&s, 2100000));

    /* A box whose reports all fail is never out of a burst. */
    box_params_t p = params(BOX_DEMO);
    box_state_t failing = {0};
    int64_t read_ms = 0;
    for (int64_t now = 0; now <= 7200000; now += 2000) {
        if (box_step(&failing, &p, now, BOX_RAW_FREE).send) {
            box_sent(&failing, false, false, now);
            assert(failing.confirm_left > 0);
            if (box_battery_due(&failing, now - read_ms)) {
                read_ms = now;
            }
        }
        assert(now - read_ms <= 2100000 + 30000);
    }
    assert(read_ms > 0);
}

/* The next try is due exactly `wait_ms` after the one at `now`, and not before. */
static void expect_camera_wait(const box_camera_t *c, int64_t now, int64_t wait_ms)
{
    assert(c->next_try_ms == now + wait_ms);
    assert(!box_camera_due(c, now + wait_ms - 1));
    assert(box_camera_due(c, now + wait_ms));
}

static void test_camera_retry(void)
{
    for (size_t i = 0; i < N_STARTS; i++) {
        int64_t now = STARTS[i];
        box_camera_t c = {0};
        assert(box_camera_due(&c, now));
        /* One failure: 20 s. A photo then ends it. */
        box_camera_tried(&c, false, now);
        expect_camera_wait(&c, now, 20000);
        now += 20000;
        box_camera_tried(&c, true, now);
        assert(box_camera_due(&c, now));
        /* The next failure is a first one again, and each further one in a row 60 s. */
        now += 2000;
        box_camera_tried(&c, false, now);
        expect_camera_wait(&c, now, 20000);
        now += 20000;
        for (int again = 0; again < 1000; again++) {
            box_camera_tried(&c, false, now);
            expect_camera_wait(&c, now, 60000);
            now += 60000;
        }
        box_camera_tried(&c, true, now);
        now += 2000;
        box_camera_tried(&c, false, now);
        expect_camera_wait(&c, now, 20000);
    }
}

/* What the 20 s are for: the bridge gives the camera up when no photo has come for
 * 30 s (PHOTO_LIMIT_S in its config.py), and one bad photo must not get that far. */
static void test_one_bad_photo_does_not_expire_the_camera(void)
{
    box_camera_t c = {0};
    int64_t photo_ms = 0, now = 2000;
    box_camera_tried(&c, true, photo_ms);
    box_camera_tried(&c, false, now); /* 4 s until the driver gives up */
    for (now += 4300; !box_camera_due(&c, now); now += 2000) {
    }
    /* Then the pings, the camera's start and its warm-up, and the upload. */
    assert(now + 3000 - photo_ms < 30000);
}

int main(int argc, char **argv)
{
    test_echo_distance();
    test_next_start();
    test_next_start_in_turn();
    test_turn();
    test_turns_do_not_put_off_a_report();
    test_battery_due();
    test_camera_retry();
    test_one_bad_photo_does_not_expire_the_camera();
    test_median_and_class();
    test_demo();
    test_saver_start();
    test_saver_standing();
    test_saver_change();
    test_report_period();
    test_mode_switch();
    test_back_off();
    test_photos_after_a_failure();
    test_change_during_back_off();
    test_want_photo();
    test_params();
    test_multipart(argc > 1 && strcmp(argv[1], "--write") == 0);
    puts("box_logic: all tests passed");
    return 0;
}
