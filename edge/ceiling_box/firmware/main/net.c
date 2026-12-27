#include "net.h"

#include <math.h>
#include <string.h>

#include "cJSON.h"
#include "esp_event.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_pm.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "lwip/sockets.h"
#include "secrets.h"

#define RETRY_MAX_S 30

#define TIMEOUT_MS 3000
/* The bridge waits a little longer for a body: 4 s, BODY_TIMEOUT_S in its server.py. */
#define UPLOAD_US (TIMEOUT_MS * INT64_C(1000))
#define CHUNK 4096
/* The bridge refuses a larger photo. */
#define PHOTO_MAX_BYTES 300000

#define BOUNDARY "box-7d3f1c9a5e2b4860c1d7"
#define TAIL "\r\n--" BOUNDARY "--\r\n"

static const char *TAG = "net";

/* Written by the event task and read by the caller's, or the other way round. */
static volatile bool s_wanted, s_joined, s_online;
static bool s_started;
static box_mode_t s_mode;
static esp_timer_handle_t s_retry;
static int s_retry_s = 1;

static esp_pm_lock_handle_t s_awake;
static esp_http_client_handle_t s_client;
/* The client's connection is still open from the last report. */
static bool s_kept;
static char s_head[2048];
/* Longer than the client's receive buffer (512): one read then empties what the
 * client has set aside of the body, which must not be left there for the next reply. */
static char s_reply[1024];

static bool worked(esp_err_t err, const char *what)
{
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "%s: %s", what, esp_err_to_name(err));
    }
    return err == ESP_OK;
}

/* ---- Wi-Fi ---- */

static void retry_later(void)
{
    ESP_LOGI(TAG, "Wi-Fi: next try in %d s", s_retry_s);
    esp_timer_start_once(s_retry, s_retry_s * UINT64_C(1000000));
    s_retry_s = s_retry_s * 2 < RETRY_MAX_S ? s_retry_s * 2 : RETRY_MAX_S;
}

/* A try that starts ends in STA_CONNECTED or STA_DISCONNECTED. */
static void connect_now(void *unused)
{
    if (s_wanted && !worked(esp_wifi_connect(), "Wi-Fi connect")) {
        retry_later();
    }
}

static void on_event(void *unused, esp_event_base_t base, int32_t id, void *data)
{
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *got = data;
        ESP_LOGI(TAG, "Wi-Fi: connected, address " IPSTR, IP2STR(&got->ip_info.ip));
        s_retry_s = 1;
        s_online = true;
    } else if (base == IP_EVENT && id == IP_EVENT_STA_LOST_IP) {
        s_online = false;
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        /* Armed, if at all, by a disconnect from before the last stop. */
        esp_timer_stop(s_retry);
        s_retry_s = 1;
        connect_now(NULL);
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_CONNECTED) {
        s_joined = true;
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_joined = false;
        s_online = false;
        if (s_wanted) {
            const wifi_event_sta_disconnected_t *lost = data;
            ESP_LOGW(TAG, "Wi-Fi: not connected, reason %d", lost->reason);
            retry_later();
        }
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_STOP) {
        s_joined = false;
        s_online = false;
    }
}

/* Out of memory here means at boot: the box restarts and tries again. */
static void init_wifi(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    const esp_timer_create_args_t retry = {.callback = connect_now, .name = "wifi_retry"};
    ESP_ERROR_CHECK(esp_timer_create(&retry, &s_retry));

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    /* Of several access points with this name the strongest, not the first one found.
     * That takes a scan of all channels, some 2.4 s, at each connect. */
    wifi_config_t config = {.sta = {.ssid = WIFI_SSID,
                                    .password = WIFI_PASSWORD,
                                    .scan_method = WIFI_ALL_CHANNEL_SCAN,
                                    .sort_method = WIFI_CONNECT_AP_BY_SIGNAL}};
    /* Without a restart: the same secrets.h would fail again. */
    worked(esp_wifi_set_config(WIFI_IF_STA, &config), "WIFI_SSID or WIFI_PASSWORD in secrets.h");
}

/* A report is two writes and a wait. With Nagle's algorithm the second write would
 * wait for the PC's delayed acknowledgement of the first, with the radio on. */
static esp_err_t on_http(esp_http_client_event_t *event)
{
    if (event->event_id == HTTP_EVENT_ON_CONNECTED) {
        int on = 1;
        setsockopt(esp_http_client_get_socket(event->client), IPPROTO_TCP, TCP_NODELAY, &on,
                   sizeof on);
    }
    return ESP_OK;
}

static void init_http(void)
{
    ESP_ERROR_CHECK(esp_pm_lock_create(ESP_PM_NO_LIGHT_SLEEP, 0, "net", &s_awake));
    const esp_http_client_config_t config = {
        .url = BRIDGE_URL,
        .method = HTTP_METHOD_POST,
        .timeout_ms = TIMEOUT_MS,
        .event_handler = on_http,
        .keep_alive_enable = true,
        .keep_alive_idle = 20, /* longer than between two reports: no probes in between */
    };
    s_client = esp_http_client_init(&config);
    if (s_client == NULL) {
        ESP_LOGE(TAG, "BRIDGE_URL in secrets.h is not a usable http:// address");
        return;
    }
    ESP_ERROR_CHECK(esp_http_client_set_header(s_client, "X-Box-Token", BOX_TOKEN));
    ESP_ERROR_CHECK(esp_http_client_set_header(s_client, "Content-Type",
                                               "multipart/form-data; boundary=" BOUNDARY));
}

void net_start(box_mode_t mode)
{
    if (s_retry == NULL) {
        init_wifi();
        init_http();
    }
    s_wanted = true;
    /* If this fails, net_ready tries again. */
    s_started = worked(esp_wifi_start(), "Wi-Fi start");
    net_set_mode(mode);
}

void net_stop(void)
{
    s_wanted = false;
    esp_timer_stop(s_retry);
    if (s_client != NULL) {
        esp_http_client_close(s_client);
        s_kept = false;
    }
    /* s_online follows the events: should this fail, the box is still connected. */
    s_started = !worked(esp_wifi_stop(), "Wi-Fi stop");
}

void net_set_mode(box_mode_t mode)
{
    s_mode = mode;
    worked(esp_wifi_set_ps(mode == BOX_SAVER ? WIFI_PS_MIN_MODEM : WIFI_PS_NONE),
           "Wi-Fi power saving");
}

int net_rssi(void)
{
    int rssi;
    return s_online && esp_wifi_sta_get_rssi(&rssi) == ESP_OK ? rssi : 0;
}

/* ---- HTTP ---- */

static bool write_all(const void *data, size_t len, int64_t deadline_us)
{
    const char *next = data;
    while (len > 0) {
        int chunk = len < CHUNK ? (int)len : CHUNK;
        if (esp_timer_get_time() > deadline_us ||
            esp_http_client_write(s_client, next, chunk) != chunk) {
            return false;
        }
        next += chunk;
        len -= chunk;
    }
    return true;
}

/* One request and its reply, which is left in s_reply. The HTTP status, or -1 when it
 * broke off: the bridge may close the connection in the middle of an upload. */
static int exchange(size_t head_len, const uint8_t *jpeg, size_t jpeg_len)
{
    size_t total = head_len;
    if (jpeg != NULL) {
        total += jpeg_len + strlen(TAIL);
    }
    int status = -1;
    if (esp_http_client_open(s_client, (int)total) == ESP_OK) {
        int64_t deadline_us = esp_timer_get_time() + UPLOAD_US;
        if (write_all(s_head, head_len, deadline_us) &&
            (jpeg == NULL || (write_all(jpeg, jpeg_len, deadline_us) &&
                              write_all(TAIL, strlen(TAIL), deadline_us))) &&
            esp_http_client_fetch_headers(s_client) >= 0) {
            int len = esp_http_client_read_response(s_client, s_reply, sizeof s_reply - 1);
            s_reply[len > 0 ? len : 0] = '\0';
            if (esp_http_client_is_complete_data_received(s_client)) {
                status = esp_http_client_get_status_code(s_client);
            }
        }
    }
    /* After a refusal the bridge may close it: only a connection in order is kept. */
    s_kept = status == 200;
    if (!s_kept) {
        esp_http_client_close(s_client);
    }
    return status;
}

/* Awake until the reply is in: asleep, the box would hear it a beacon later. */
static int send_report(size_t head_len, const uint8_t *jpeg, size_t jpeg_len)
{
    esp_pm_lock_acquire(s_awake);
    bool kept = s_kept;
    int status = exchange(head_len, jpeg, jpeg_len);
    if (status < 0 && kept) {
        /* The bridge closes a connection that is idle for 30 s, and has forgotten it
         * after a restart. That shows only when it is used. */
        ESP_LOGI(TAG, "the kept connection was gone, trying a new one");
        status = exchange(head_len, jpeg, jpeg_len);
    }
    esp_pm_lock_release(s_awake);
    return status;
}

static void log_refusal(int status)
{
    if (status == 401) {
        ESP_LOGE(TAG, "401: BOX_TOKEN in secrets.h is not in the bridge's box-tokens.yaml");
    } else if (status == 404) {
        ESP_LOGE(TAG, "404: check that BOX_ID in secrets.h is the box whose token "
                      "BOX_TOKEN is, and that BRIDGE_URL ends in /box/v1/report");
    } else {
        ESP_LOGW(TAG, "the bridge answered %d: %.120s", status, s_reply);
    }
}

static void take_number(const cJSON *json, const char *name, double *value)
{
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(json, name);
    if (cJSON_IsNumber(item)) {
        *value = item->valuedouble;
    }
}

static bool read_reply(box_reply_t *reply)
{
    cJSON *json = cJSON_Parse(s_reply);
    if (!cJSON_IsObject(json)) {
        cJSON_Delete(json);
        ESP_LOGW(TAG, "a 200 whose body is not a JSON object");
        return false;
    }
    const cJSON *mode = cJSON_GetObjectItemCaseSensitive(json, "mode");
    if (cJSON_IsString(mode) && strcmp(mode->valuestring, "demo") == 0) {
        reply->mode = BOX_DEMO;
    } else if (cJSON_IsString(mode) && strcmp(mode->valuestring, "saver") == 0) {
        reply->mode = BOX_SAVER;
    }
    take_number(json, "measure_s", &reply->measure_s);
    take_number(json, "report_s", &reply->report_s);
    take_number(json, "measure_in_ms", &reply->measure_in_ms);
    const cJSON *threshold = cJSON_GetObjectItemCaseSensitive(json, "threshold_mm");
    if (cJSON_IsNumber(threshold)) {
        reply->threshold_mm = threshold->valueint; /* cJSON holds it within an int */
    }
    reply->want_photo = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(json, "want_photo"));
    cJSON_Delete(json);
    return true;
}

bool net_ready(void)
{
    static const char *logged;
    if (!s_started) {
        net_start(s_mode);
    }
    const char *missing = NULL;
    if (s_client == NULL) {
        missing = "BRIDGE_URL in secrets.h is not a usable http:// address";
    } else if (!s_joined) {
        missing = "Wi-Fi is not connected";
    } else if (!s_online) {
        missing = "Wi-Fi is connected, but the router has not given the box an address";
    }
    if (missing != NULL && missing != logged) {
        ESP_LOGW(TAG, "nothing can be sent: %s", missing);
    }
    logged = missing;
    return missing == NULL;
}

bool net_post(const box_report_t *report, const uint8_t *jpeg, size_t len, box_reply_t *reply)
{
    if (!net_ready()) {
        return false;
    }
    if (jpeg != NULL && len > PHOTO_MAX_BYTES) {
        ESP_LOGW(TAG, "a photo of %u bytes is too large, left out", (unsigned)len);
        jpeg = NULL;
    }
    int head_len = box_multipart_head(s_head, sizeof s_head, BOUNDARY, report, jpeg != NULL);
    if (head_len < 0) {
        ESP_LOGE(TAG, "BOX_ID in secrets.h is too long or has a quote or a line break");
        return false;
    }

    int status = send_report(head_len, jpeg, len);
    if (status < 0) {
        ESP_LOGW(TAG, "no answer from " BRIDGE_URL);
        return false;
    }
    if (status != 200) {
        log_refusal(status);
        return false;
    }
    return read_reply(reply);
}
