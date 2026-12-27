idf_component_register(SRCS "app_main.c" "sonar.c" "camera.c" "battery.c" "net.c"
                       PRIV_REQUIRES box_logic esp32-camera esp_adc esp_driver_gpio esp_event
                                     esp_http_client esp_netif esp_pm esp_psram esp_system
                                     esp_timer esp_wifi json lwip)
