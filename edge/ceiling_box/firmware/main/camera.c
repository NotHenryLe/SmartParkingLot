#include "camera.h"

#include <stdbool.h>

#include "board.h"
#include "esp_camera.h"
#include "esp_log.h"
#include "esp_pm.h"
#include "esp_timer.h"

/* The sensor's own black and white effect. */
#define EFFECT_GREY 2
/* The driver's default, 61 kB, is small for a sharp VGA photo, and one that does not
 * fit is lost. */
#define JPEG_BUFFER_BYTES (128 * 1024)
/* At most one buffered frame and one already under way are older than the call. */
#define TRIES 3
/* Dropped after power-up, while the automatic exposure still settles. In the saver mode
 * most photos are the first one after it. By calculation 80 ms each, 0.64 s in all: the
 * sensor makes 25 frames a second here (VGA from its SVGA mode, 20 MHz), and with one
 * buffer the driver catches every second one. */
#define WARM_UP_FRAMES 8
/* When frames come slowly, because most arrive spoilt, the distances must not wait. */
#define WARM_UP_MAX_US 2000000

static const char *TAG = "camera";

static const camera_config_t CONFIG = {
    .pin_pwdn = PIN_CAM_PWDN,
    .pin_reset = -1,
    .pin_xclk = PIN_CAM_XCLK,
    .pin_sccb_sda = PIN_CAM_SDA,
    .pin_sccb_scl = PIN_CAM_SCL,
    .pin_d7 = PIN_CAM_D7,
    .pin_d6 = PIN_CAM_D6,
    .pin_d5 = PIN_CAM_D5,
    .pin_d4 = PIN_CAM_D4,
    .pin_d3 = PIN_CAM_D3,
    .pin_d2 = PIN_CAM_D2,
    .pin_d1 = PIN_CAM_D1,
    .pin_d0 = PIN_CAM_D0,
    .pin_vsync = PIN_CAM_VSYNC,
    .pin_href = PIN_CAM_HREF,
    .pin_pclk = PIN_CAM_PCLK,
    .xclk_freq_hz = 20000000,
    .ledc_timer = LEDC_TIMER_0,
    .ledc_channel = LEDC_CHANNEL_0,
    .pixel_format = PIXFORMAT_JPEG,
    .frame_size = FRAMESIZE_VGA,
    .jpeg_quality = 12,
    .fb_count = 1,
    .fb_location = CAMERA_FB_IN_PSRAM,
    .grab_mode = CAMERA_GRAB_WHEN_EMPTY,
    .jpeg_buffer_size = JPEG_BUFFER_BYTES,
};

static esp_pm_lock_handle_t s_steady;
static camera_fb_t *s_frame;
static bool s_on;

/* The driver leaves the camera powered. The hold keeps it off through light sleep and
 * a reset, until camera_on ends it. */
void camera_power_down(void)
{
    gpio_set_level(PIN_CAM_PWDN, 1);
    const gpio_config_t pwdn = {.pin_bit_mask = BIT64(PIN_CAM_PWDN), .mode = GPIO_MODE_OUTPUT};
    gpio_config(&pwdn);
    gpio_hold_en(PIN_CAM_PWDN);
}

esp_err_t camera_on(void)
{
    if (s_on) {
        return ESP_OK;
    }
    if (s_steady == NULL) {
        esp_err_t err = esp_pm_lock_create(ESP_PM_CPU_FREQ_MAX, 0, "camera", &s_steady);
        if (err != ESP_OK) {
            return err;
        }
    }
    esp_pm_lock_acquire(s_steady);
    gpio_hold_dis(PIN_CAM_PWDN);
    esp_err_t err = esp_camera_init(&CONFIG);
    if (err != ESP_OK) {
        camera_power_down();
        esp_pm_lock_release(s_steady);
        return err;
    }
    s_on = true;

    sensor_t *sensor = esp_camera_sensor_get();
    if (sensor->set_special_effect(sensor, EFFECT_GREY) != 0) {
        ESP_LOGW(TAG, "the photos stay in colour");
    }
    int64_t on_us = esp_timer_get_time();
    for (int i = 0; i < WARM_UP_FRAMES && esp_timer_get_time() - on_us < WARM_UP_MAX_US; i++) {
        camera_fb_t *frame = esp_camera_fb_get(); /* gives up after 4 s */
        if (frame == NULL) {
            camera_off();
            return ESP_ERR_TIMEOUT;
        }
        esp_camera_fb_return(frame);
    }
    return ESP_OK;
}

esp_err_t camera_shot(const uint8_t **jpeg, size_t *len)
{
    if (!s_on) {
        return ESP_ERR_INVALID_STATE;
    }
    camera_release();
    /* The driver fills its buffer as soon as it is free, so the first frame it hands
     * out may be as old as the last shot. */
    int64_t asked_us = esp_timer_get_time();
    for (int i = 0; i < TRIES; i++) {
        camera_fb_t *frame = esp_camera_fb_get(); /* gives up after 4 s */
        if (frame == NULL) {
            return ESP_ERR_TIMEOUT;
        }
        int64_t began_us = frame->timestamp.tv_sec * INT64_C(1000000) + frame->timestamp.tv_usec;
        if (began_us >= asked_us) {
            s_frame = frame;
            *jpeg = frame->buf;
            *len = frame->len;
            return ESP_OK;
        }
        esp_camera_fb_return(frame);
    }
    return ESP_ERR_TIMEOUT;
}

void camera_release(void)
{
    if (s_frame != NULL) {
        esp_camera_fb_return(s_frame);
        s_frame = NULL;
    }
}

void camera_off(void)
{
    if (!s_on) {
        return;
    }
    /* A frame still out is not given back first: without a free buffer the driver's
     * task on the other core has nothing to do while deinit frees all it works with. */
    s_frame = NULL;
    esp_err_t err = esp_camera_deinit();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "deinit: %s", esp_err_to_name(err));
    }
    s_on = false;
    camera_power_down();
    esp_pm_lock_release(s_steady);
}
