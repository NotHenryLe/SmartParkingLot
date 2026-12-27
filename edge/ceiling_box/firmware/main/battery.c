#include "battery.h"

#include "board.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

/* The pin sees half of 3.0-4.2 V. 12 dB is good up to 2.45 V, 6 dB only to 1.75 V. */
#define ATTENUATION ADC_ATTEN_DB_12
#define DIVIDER 2
#define READS 16
/* The pad's pull-up, on since the reset, is off only now: let the 50k source win. */
#define SETTLE_MS 10

static const char *TAG = "battery";

static esp_err_t read_pin_mv(adc_oneshot_unit_handle_t adc, adc_cali_handle_t cali, int *mv)
{
    const adc_oneshot_chan_cfg_t channel = {.atten = ATTENUATION, .bitwidth = ADC_BITWIDTH_12};
    esp_err_t err = adc_oneshot_config_channel(adc, BATTERY_ADC_CHANNEL, &channel);
    if (err != ESP_OK) {
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(SETTLE_MS));
    int sum = 0;
    for (int i = 0; i < READS; i++) {
        int raw;
        err = adc_oneshot_read(adc, BATTERY_ADC_CHANNEL, &raw);
        if (err != ESP_OK) {
            return err; /* ESP_ERR_TIMEOUT: Wi-Fi has ADC2 */
        }
        sum += raw;
    }
    return adc_cali_raw_to_voltage(cali, (sum + READS / 2) / READS, mv);
}

int battery_read_mv(void)
{
    adc_oneshot_unit_handle_t adc = NULL;
    adc_cali_handle_t cali = NULL;
    int pin_mv = 0;

    /* Taken and given back each time, because the ADC draws current while it is held. */
    const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_2};
    esp_err_t err = adc_oneshot_new_unit(&unit, &adc);
    if (err == ESP_OK) {
        const adc_cali_line_fitting_config_t line = {
            .unit_id = ADC_UNIT_2,
            .atten = ATTENUATION,
            .bitwidth = ADC_BITWIDTH_12,
            .default_vref = 1100, /* for an old chip without a calibration of its own */
        };
        err = adc_cali_create_scheme_line_fitting(&line, &cali);
    }
    if (err == ESP_OK) {
        err = read_pin_mv(adc, cali, &pin_mv);
    }
    if (cali != NULL) {
        adc_cali_delete_scheme_line_fitting(cali);
    }
    if (adc != NULL) {
        adc_oneshot_del_unit(adc);
    }
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "not read: %s", esp_err_to_name(err));
        return -1;
    }
    return pin_mv * DIVIDER;
}
