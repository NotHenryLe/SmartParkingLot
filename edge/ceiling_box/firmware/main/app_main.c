/* The ceiling box: measure, take a photo when it is due, report to the bridge, wait.
 * What to do when is decided by box_logic, which is tested on the PC. */
#include <math.h>

#include "battery.h"
#include "board.h"
#include "box_logic.h"
#include "camera.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_pm.h"
#include "esp_psram.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "net.h"
#include "secrets.h"
#include "sonar.h"

#define FW_VERSION "box-0.2.0"

#define SAMPLES 5

/* Longer than a slow loop that is still in order: the pings 0.3 s, the search for a
 * camera whose bus hangs 18 s, two exchanges with the bridge 39 s, the battery 1 s, the
 * wait for its turn 20 s. The camera's 18 s are not its worst case: a bus that hangs
 * only after the camera was found costs up to a second for each access while it is set
 * up. A loop that takes longer than this, for whatever reason, ends in a reboot. */
#define HANG_MS 90000

static const char *TAG = "box";

static esp_timer_handle_t s_hang;

static int64_t now_ms(void)
{
    return esp_timer_get_time() / 1000;
}

/* Not esp_restart: that first stops Wi-Fi, which may be what hangs. */
static void on_hang(void *unused)
{
    esp_system_abort("the measuring loop hangs");
}

/* Two watchdogs. The task watchdog catches a CPU that is stuck, but its clock stands
 * still in light sleep, so in the saver mode it could take many minutes to notice a
 * loop that only waits. The timer counts through sleep. Both reboot. */
static void watch_start(void)
{
    const esp_task_wdt_config_t config = {
        .timeout_ms = HANG_MS,
        .idle_core_mask = BIT(0) | BIT(1),
        .trigger_panic = true,
    };
    ESP_ERROR_CHECK(esp_task_wdt_reconfigure(&config));
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    const esp_timer_create_args_t hang = {.callback = on_hang, .name = "hang"};
    ESP_ERROR_CHECK(esp_timer_create(&hang, &s_hang));
    ESP_ERROR_CHECK(esp_timer_start_once(s_hang, HANG_MS * UINT64_C(1000)));
}

static void watch_feed(void)
{
    esp_task_wdt_reset();
    esp_timer_restart(s_hang, HANG_MS * UINT64_C(1000));
}

/* Held low from here on, through light sleep and the next reset. */
static void flash_led_off(void)
{
    gpio_set_level(PIN_FLASH_LED, 0);
    const gpio_config_t led = {.pin_bit_mask = BIT64(PIN_FLASH_LED), .mode = GPIO_MODE_OUTPUT};
    gpio_config(&led);
    gpio_hold_en(PIN_FLASH_LED);
}

static void set_sleep(box_mode_t mode)
{
    const esp_pm_config_t config = {
        .max_freq_mhz = 160, .min_freq_mhz = 40, .light_sleep_enable = mode == BOX_SAVER};
    esp_err_t err = esp_pm_configure(&config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "power management: %s", esp_err_to_name(err));
    }
}

static const char *mode_name(box_mode_t mode)
{
    return mode == BOX_SAVER ? "saver" : "demo";
}

static int read_battery(void)
{
    int mv = battery_read_mv();
    ESP_LOGI(TAG, "battery_mv=%d", mv);
    return mv;
}

/* A leak shows over days, in lines of the same mode: the demo mode keeps the camera's
 * buffers. In the saver mode dma_block must hold the 32 kB that the camera needs each
 * time it is switched on. */
static void log_memory(box_mode_t mode)
{
    ESP_LOGI(TAG, "memory: mode=%s heap=%u dma_block=%u psram=%u stack_left=%u",
             mode_name(mode), (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_DMA),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)uxTaskGetStackHighWaterMark(NULL));
}

/* False leaves the camera off and *jpeg alone: the report goes without a photo. */
static bool take_photo(int64_t at_ms, const uint8_t **jpeg, size_t *len)
{
    static box_camera_t camera;
    if (!box_camera_due(&camera, at_ms)) {
        return false;
    }
    esp_err_t err = camera_on();
    if (err == ESP_OK) {
        err = camera_shot(jpeg, len);
    }
    box_camera_tried(&camera, err == ESP_OK, at_ms);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "no photo (%s), next try in %d s", esp_err_to_name(err),
                 (int)((camera.next_try_ms - at_ms) / 1000));
        camera_off();
    }
    return err == ESP_OK;
}

static const char *raw_name(box_raw_t raw)
{
    return raw == BOX_RAW_OCCUPIED ? "occupied" : raw == BOX_RAW_FREE ? "free" : "no_echo";
}

static void wait_until(int64_t at_ms)
{
    int64_t left_ms;
    while ((left_ms = at_ms - now_ms()) > 0) {
        vTaskDelay(pdMS_TO_TICKS((uint32_t)left_ms) + 1);
    }
}

static void box_task(void *unused)
{
    box_params_t params = box_params_default();
    box_state_t state = {0};
    uint32_t seq = 0;

    watch_start();
    sonar_init();
    set_sleep(params.mode);
    int battery_mv = read_battery(); /* before Wi-Fi first starts */
    int64_t battery_ms = now_ms();
    net_start(params.mode);

    /* When this measurement was due, to the ms: the box's turn is kept from one to the
     * next, and would drift with the real time. */
    int64_t start_ms = now_ms();
    for (;;) {
        watch_feed();
        int64_t turn_ms = -1;

        int32_t samples[SAMPLES];
        int valid;
        sonar_sample(samples, SAMPLES);
        int median_mm = box_median(samples, SAMPLES, &valid);
        box_raw_t raw = box_classify(median_mm, valid, params.threshold_mm);

        box_action_t action = box_step(&state, &params, start_ms, raw);
        const uint8_t *jpeg = NULL;
        size_t jpeg_len = 0;
        bool ok = false;
        if (action.send) {
            box_reply_t reply = {.mode = params.mode,
                                 .measure_s = NAN,
                                 .report_s = NAN,
                                 .measure_in_ms = NAN,
                                 .threshold_mm = params.threshold_mm};
            /* Without a network it is a failed send, but costs no photo. */
            if (net_ready()) {
                if (action.photo) {
                    take_photo(start_ms, &jpeg, &jpeg_len);
                }
                const box_report_t report = {
                    .box_id = BOX_ID,
                    .fw_version = FW_VERSION,
                    .seq = seq++,
                    .uptime_s = (uint32_t)(now_ms() / 1000),
                    .mode = params.mode,
                    .samples_mm = samples,
                    .n_samples = SAMPLES,
                    .battery_mv = battery_mv,
                    .rssi = net_rssi(),
                };
                ok = net_post(&report, jpeg, jpeg_len, &reply);
            }
            int64_t replied_ms = now_ms();
            box_sent(&state, ok, reply.want_photo, start_ms);
            if (ok) {
                box_mode_t before = params.mode;
                box_params_apply(&params, reply.mode, reply.measure_s, reply.report_s,
                                 reply.threshold_mm);
                turn_ms = box_turn_ms(reply.measure_in_ms, replied_ms, params.measure_ms);
                if (params.mode != before) {
                    ESP_LOGI(TAG, "mode %s", mode_name(params.mode));
                    net_set_mode(params.mode);
                    set_sleep(params.mode);
                }
            }
        }
        /* On for the next photo, if that is due at the next measurement. Off after a
         * failed send, in the demo mode too: every box starts in it, and may have to
         * wait for the bridge for days. */
        if (ok && (params.mode == BOX_DEMO || state.confirm_left > 0)) {
            camera_release();
        } else {
            camera_off();
        }
        ESP_LOGI(TAG, "raw=%s median_mm=%d send=%d photo=%d ok=%d ms=%d", raw_name(raw),
                 median_mm, action.send, jpeg != NULL, ok, (int)(now_ms() - start_ms));

        /* Right after a report, so that Wi-Fi has until the next one to come back. */
        if (action.send && box_battery_due(&state, start_ms - battery_ms)) {
            log_memory(params.mode); /* always here, so that the lines compare */
            net_stop();
            battery_mv = read_battery();
            battery_ms = start_ms;
            net_start(params.mode);
        }

        start_ms = box_next_start_ms(start_ms, params.measure_ms, turn_ms, now_ms());
        wait_until(start_ms);
    }
}

void app_main(void)
{
    flash_led_off();
    camera_power_down();
    ESP_LOGI(TAG, "firmware %s, %s, reset reason %d", FW_VERSION, BOX_ID,
             (int)esp_reset_reason());
    if (!esp_psram_is_initialized()) {
        ESP_LOGE(TAG, "no PSRAM: the reports go without photos");
    }
    /* On core 1: Wi-Fi, TCP/IP and the camera driver's task are on core 0. */
    if (xTaskCreatePinnedToCore(box_task, "box", 8192, NULL, 5, NULL, 1) != pdPASS) {
        esp_system_abort("no memory for the box task");
    }
}
