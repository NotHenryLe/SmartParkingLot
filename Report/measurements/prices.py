#!/usr/bin/env python3
"""Shop prices of the lot's bill of materials (docs/07-hardware-bom.md), read from the shops' own pages.

    python Report/measurements/prices.py        # writes results/prices.json

Quantities are the 60-bay lot's, from docs/07 section 2. The section "upgrade" is the optional zone cameras
with their computers; the lot without it is the sum of all other sections. An item for which no Vietnamese shop shows a
price (steel poles, cable by the metre, site work) is listed as unpriced and stays out of every total.
"""

import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common

AGENT = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
H, I, C = "https://hshop.vn/", "https://icdayroi.com/", "https://chotroihn.vn/"
T = "https://dientutuyetnga.com/products/"
CAMERA = "https://phongvu.vn/camera-ip-hikvision-ds-2cd1023g2-liu-2mp-than-tru--s260900574"

SWITCH = "https://phongvu.vn/switch-tplink-tlsg108-8-cong--s200500010"
#: Page and variant of the parts of one Raspberry Pi 5: board, cooler, supply, M.2 adapter, drive.
PI = [(H + "may-tinh-raspberry-pi-5-made-in-uk", "8GB"), (H + "tan-nhiet-raspberry-pi-5-heatsink-pwm-fan", None),
      (H + "nguon-chinh-hang-official-raspberry-pi-5-power-supply-5vdc-5a-27w-usb-c", None),
      (H + "mach-waveshare-pcie-to-m-2-adapter-board-d-for-raspberry-pi-5", None),
      (H + "o-cung-ssd-m-2-2280-nvme-pcie-lexar-raspberry-pi-jetson-nano", None)]

#: section, key, what, quantity, how many of the shop's articles make one unit, page, variant
ITEMS = [
    ("gate", "G1", "Plate camera, 2 MP IP bullet, infrared", 4, 1, CAMERA, None),
    ("gate", "G2", "Context camera, USB Full HD", 4, 1, C + "webcam-usb-do-phan-giai-full-hd-1080p-usb-30fps", None),
    ("gate", "G4", "RFID reader MFRC522", 4, 1, H + "mach-rfid-rc522-nfc-13-56mhz", None),
    ("gate", "G5", "MIFARE card", 70, 1, I + "the-trang-nfc-rfid-13-56-mhz", None),
    ("gate", "G6", "Presence sensor E18-D80NK", 4, 1,
     H + "cam-bien-vat-can-hong-ngoai-e18-d80nk-adjustable-ir-infrared-proximity-sensor", None),
    ("gate", "G7", "Barrier servo, 20 kg cm", 4, 1, I + "dong-co-rc-servo-td8120mg-20kg", None),
    ("gate", "G9", "ESP32-S3 DevKitC", 4, 1, I + "module-wifi-bluetooth-wroom-1-n16r8-esp32-s3-devkitc-1", None),
    ("gate", "G10a", "Traffic light module", 4, 1, I + "mach-led-giao-thong-5v", None),
    ("gate", "G10b", "Buzzer module", 4, 1, I + "module-buzzer-5v", None),
    ("gate", "G12", "Sealed enclosure", 4, 1, C + "hop-nhua-263x185x95mm-chong-nuoc-kt", None),
    ("box", "B1", "ESP32-CAM with OV2640 camera", 66, 1, T + "esp32-cam-module-wifi-esp32-camera-ov2640", None),
    ("box", "B2", "HC-SR04 ranging module", 66, 1, H + "cam-bien-sieu-am-srf04", None),
    ("box", "B3", "Step-down converter MP1584EN, 24 V to 5 V", 66, 1, C + "module-buck-3a-mp1584en-mini", None),
    ("box", "B4", "Sealed enclosure, 115x90x55 mm", 66, 1, C + "hop-nhua-115x90x55mm-chong-nuoc-ct", None),
    ("box", "B5", "Programming base for the ESP32-CAM", 2, 1, I + "de-nap-chuong-trinh-esp32-cam", None),
    ("box", "B6", "24 V 2 A supply, one for ten boxes", 6, 1, I + "nguon-xung-24v2a-nguon-to-ong", None),
    ("box", "B7", "Aluminium profile 20x20, one metre", 120, 2, I + "nhom-dinh-hinh-20x20-dai-50cm", None),
    ("server", "P1", "Raspberry Pi 5, 8 GB", 1, 1, *PI[0]),
    ("server", "P2", "Active cooler", 1, 1, *PI[1]),
    ("server", "P3", "27 W power supply", 1, 1, *PI[2]),
    ("server", "P4a", "M.2 adapter board", 1, 1, *PI[3]),
    ("server", "P4b", "NVMe drive, 250 GB", 1, 1, *PI[4]),
    ("server", "P5", "Mini PC, Intel N100", 1, 1,
     "https://www.thegioididong.com/may-tinh-de-ban/minipc-msi-cubi-n-adl-235xvn-n100", None),
    ("server", "P6", "Hailo-8L accelerator, 13 TOPS", 1, 1,
     H + "raspberry-pi-ai-kit-m-2-hat-with-13-tops-hailo-8l-ai-acceleration-module", None),
    ("display", "D1", "Monitor, 24 inch", 1, 1, "https://www.phucanh.vn/man-hinh-viewsonic-va2432-h-2.html", None),
    ("display", "D2", "Raspberry Pi Zero 2 W", 1, 1, H + "may-tinh-raspberry-pi-zero-2-w", None),
    ("network", "N1", "Gigabit switch, eight ports", 1, 1, SWITCH, None),
    ("network", "N2", "Wi-Fi access point, two bands", 2, 1,
     "https://www.phucanh.vn/bo-thu-phat-tp-link-eap225-ac1200mbps.html", None),
    ("network", "N3", "5 V 5 A supply", 1, 1, I + "nguon-xung-5v5a-nguon-to-ong", None),
    ("network", "N4", "12 V 5 A supply", 2, 1, I + "nguon-xung-12v5a-nguon-to-ong", None),
    ("network", "N5", "Buck converter LM2596", 10, 1, H + "mach-giamop-dc-lm2596-3a", None),
    ("network", "N7", "UPS, 500 VA", 1, 1, "https://www.phucanh.vn/bo-luu-dien-offline-santak-tg500.html", None),
    ("network", "N10", "Junction box", 10, 1, C + "hop-nhua-200x120x75mm-chong-nuoc-ct", None),
    ("upgrade", "C1", "Zone camera, 2 MP IP bullet, infrared", 7, 1, CAMERA, None),
    ("upgrade", "C2", "12 V supply for the camera", 7, 1, I + "nguon-adapter-12v5a", None),
    ("upgrade", "C3", "Raspberry Pi 5, 8 GB", 4, 1, *PI[0]),
    ("upgrade", "C4", "Active cooler", 4, 1, *PI[1]),
    ("upgrade", "C5", "27 W power supply", 4, 1, *PI[2]),
    ("upgrade", "C6a", "M.2 adapter board", 4, 1, *PI[3]),
    ("upgrade", "C6b", "NVMe drive, 250 GB", 4, 1, *PI[4]),
    ("upgrade", "C7", "Gigabit switch, eight ports", 2, 1, SWITCH, None),
]
UNPRICED = {
    "gate": ["infrared illuminator", "barrier arm", "camera pole"],
    "box": ["two-core cable from the 24 V supplies", "capacitor, resistors and fuse of a box"],
    "server": [],
    "display": ["stand and weatherproof housing"],
    "network": ["wiring, trunking and glands"],
    "upgrade": ["pole, 5 to 6 m, with cross-arm", "outdoor network cable"],
}


def read(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as answer:
        return answer.read().decode("utf-8", "replace")


def price(item: tuple) -> dict:
    section, key, what, quantity, pieces, url, variant = item
    base = {"section": section, "key": key, "what": what, "quantity": quantity, "url": url}
    try:
        if url.startswith((H, I, C)):  # one shop platform: a product's data is at <page>.js
            product = json.loads(read(url + ".js"))
            chosen = [v for v in product["variants"] if variant is None or v["title"] == variant]
            unit, name, stock = min(v["price"] for v in chosen), product["name"], any(v["available"] for v in chosen)
        elif url.startswith(T):
            product = json.loads(read(url + ".json"))["product"]
            chosen = [v for v in product["variants"] if variant is None or v["title"] == variant]
            unit, name = min(float(v["price"]) for v in chosen), product["title"]
            stock = any(v["available"] for v in chosen)
        else:
            page = read(url)
            unit = float(re.search(r'"price"\s*:\s*"?(\d{5,9})', page).group(1))
            name = re.sub(r"\s+", " ", re.search(r"<title[^>]*>(.*?)</title>", page, re.DOTALL).group(1)).strip()
            stock = "schema.org/InStock" in page
    except Exception as error:  # noqa: BLE001 - one shop's failure must not hide the others
        return {**base, "error": f"{type(error).__name__}: {error}"}
    return {**base, "article": name, "unit_vnd": round(unit) * pieces, "in_stock": stock,
            "total_vnd": round(unit) * pieces * quantity}


def main() -> int:
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(price, ITEMS))
    failed = [r for r in rows if "error" in r]
    for row in rows:
        print(row["key"], row.get("unit_vnd"), row.get("in_stock"), row.get("error", row.get("article")))
    if failed:
        print("not saved:", len(failed), "pages failed")
        return 1
    sections = list(dict.fromkeys(r["section"] for r in rows))
    totals = {s: sum(r["total_vnd"] for r in rows if r["section"] == s) for s in sections}
    common.save("prices", {**common.stamp("prices.py"), "evidence": "shop pages", "items": rows,
                           "section_totals_vnd": totals, "total_vnd": sum(v for k, v in totals.items() if k != "upgrade"),
                           "unpriced": UNPRICED})
    print(totals, sum(totals.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
