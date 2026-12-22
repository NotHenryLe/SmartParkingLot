/* The pins of the AI-Thinker ESP32-CAM, and what the box hangs on the free ones. */
#pragma once

#include "driver/gpio.h"

/* The camera's connector. Its reset is not wired. */
#define PIN_CAM_PWDN GPIO_NUM_32
#define PIN_CAM_XCLK GPIO_NUM_0
#define PIN_CAM_SDA GPIO_NUM_26
#define PIN_CAM_SCL GPIO_NUM_27
#define PIN_CAM_D7 GPIO_NUM_35
#define PIN_CAM_D6 GPIO_NUM_34
#define PIN_CAM_D5 GPIO_NUM_39
#define PIN_CAM_D4 GPIO_NUM_36
#define PIN_CAM_D3 GPIO_NUM_21
#define PIN_CAM_D2 GPIO_NUM_19
#define PIN_CAM_D1 GPIO_NUM_18
#define PIN_CAM_D0 GPIO_NUM_5
#define PIN_CAM_VSYNC GPIO_NUM_25
#define PIN_CAM_HREF GPIO_NUM_23
#define PIN_CAM_PCLK GPIO_NUM_22

/* The HC-SR04P, powered from 3V3. */
#define PIN_TRIG GPIO_NUM_14
#define PIN_ECHO GPIO_NUM_13

/* The middle of the battery's 100k/100k divider: GPIO15, which is ADC2 channel 3. */
#define BATTERY_ADC_CHANNEL ADC_CHANNEL_3

/* The bright LED beside the lens. */
#define PIN_FLASH_LED GPIO_NUM_4
