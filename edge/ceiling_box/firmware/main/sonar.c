#include "sonar.h"

#include "board.h"
#include "box_logic.h"
#include "esp_err.h"
#include "esp_pm.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define PING_EVERY_MS 60
#define TRIGGER_US 10
/* From the trigger to the end of the echo: 4 m is 23.3 ms. */
#define TIMEOUT_US 25000

static esp_pm_lock_handle_t s_awake;

void sonar_init(void)
{
    ESP_ERROR_CHECK(esp_pm_lock_create(ESP_PM_NO_LIGHT_SLEEP, 0, "sonar", &s_awake));
    gpio_set_level(PIN_TRIG, 0);
    const gpio_config_t trig = {.pin_bit_mask = BIT64(PIN_TRIG), .mode = GPIO_MODE_OUTPUT};
    ESP_ERROR_CHECK(gpio_config(&trig));
    /* Pulled down, so that a sensor that is not connected is silent. */
    const gpio_config_t echo = {.pin_bit_mask = BIT64(PIN_ECHO),
                                .mode = GPIO_MODE_INPUT,
                                .pull_down_en = GPIO_PULLDOWN_ENABLE};
    ESP_ERROR_CHECK(gpio_config(&echo));
}

/* When ECHO reaches the level, or -1 when the deadline comes first. Busy-waiting also
 * keeps the CPU at full speed: a running task holds the frequency up. */
static int64_t wait_for(int level, int64_t deadline_us)
{
    int64_t now_us;
    do {
        now_us = esp_timer_get_time();
        if (gpio_get_level(PIN_ECHO) == level) {
            return now_us;
        }
    } while (now_us < deadline_us);
    return -1;
}

static int32_t ping(void)
{
    if (gpio_get_level(PIN_ECHO) != 0) {
        return -1; /* still answering the last ping: a new one would not be its echo */
    }
    gpio_set_level(PIN_TRIG, 1);
    esp_rom_delay_us(TRIGGER_US);
    gpio_set_level(PIN_TRIG, 0);

    int64_t deadline_us = esp_timer_get_time() + TIMEOUT_US;
    int64_t from_us = wait_for(1, deadline_us);
    if (from_us < 0) {
        return -1;
    }
    int64_t to_us = wait_for(0, deadline_us);
    return to_us < 0 ? -1 : box_echo_mm(to_us - from_us);
}

void sonar_sample(int32_t *mm, int n)
{
    TickType_t last = xTaskGetTickCount();
    for (int i = 0; i < n; i++) {
        if (i > 0) {
            vTaskDelayUntil(&last, pdMS_TO_TICKS(PING_EVERY_MS));
        }
        esp_pm_lock_acquire(s_awake);
        mm[i] = ping();
        esp_pm_lock_release(s_awake);
    }
}
