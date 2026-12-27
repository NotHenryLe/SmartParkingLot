/* Copy to secrets.h (git-ignored) and fill in. */
#pragma once

#define WIFI_SSID "CHANGEME" /* 2.4 GHz: the ESP32 has no 5 GHz */
#define WIFI_PASSWORD "CHANGEME"

/* The whole address that the bridge prints when it starts, with the PC's IP address. */
#define BRIDGE_URL "http://192.168.1.10:8090/box/v1/report"

/* The same as BOX_TOKEN in the bridge's .env and box_id in its config.yaml. */
#define BOX_TOKEN "CHANGEME"
#define BOX_ID "box-1"
