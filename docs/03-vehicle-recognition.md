# 03 — Vehicle Recognition Module

Covers FR-3.x and FR-4.x: plate detection + OCR, body-type classification, dominant colour extraction, and the binding of all of it to an RFID card UID.

---

## 1. Pipeline

```
presence trigger
      │
      ▼
┌─────────────────┐
│ capture burst   │  5 frames @ 5 fps, 1920×1080, fixed exposure
└────────┬────────┘
         ▼
┌─────────────────┐
│ vehicle detect  │  YOLO11n, COCO classes {car, bus, truck}
│                 │  → keep the largest box near the trigger line
└────────┬────────┘
         ├──────────────────────────────┬──────────────────────────┐
         ▼                              ▼                          ▼
┌─────────────────┐          ┌──────────────────┐      ┌────────────────────┐
│ plate detect    │          │ body-type head   │      │ colour extraction  │
│ YOLO11n (1 cls) │          │ MobileNetV3-S    │      │ ROI + white balance│
└────────┬────────┘          │ or YOLO11n-cls   │      │ + k-means (HSV/Lab)│
         ▼                   └────────┬─────────┘      └──────────┬─────────┘
┌─────────────────┐                   │                           │
│ rectify         │  4-point warp     │                           │
│ + line split    │  1-line / 2-line  │                           │
└────────┬────────┘                   │                           │
         ▼                            │                           │
┌─────────────────┐                   │                           │
│ OCR             │                   │                           │
└────────┬────────┘                   │                           │
         ▼                            │                           │
┌─────────────────┐                   │                           │
│ normalise +     │                   │                           │
│ format validate │                   │                           │
│ + confusion fix │                   │                           │
└────────┬────────┘                   │                           │
         └──────────┬─────────────────┴───────────────────────────┘
                    ▼
        ┌───────────────────────────┐
        │ vote across the 5 frames  │  majority on plate string,
        │ → single result + conf    │  mean-max on type/colour
        └───────────┬───────────────┘
                    ▼
        create PENDING session  →  await RFID bind  →  OPEN
```

Design point: **type and colour are computed from the vehicle box, not the plate box**, and they run in parallel with the OCR branch. They add ~15 ms on top of a detection you are already doing, so they are effectively free.

---

## 2. Vietnamese plate specifics you must design for

| Property | Detail | Consequence for the pipeline |
|---|---|---|
| Two physical formats | Long 1-line plate and square 2-line plate. A car often has a long plate at the front and a square plate at the rear; a motorbike carries a square 2-line plate, or the one-line form `59-F1 234.56` | The OCR stage **must** handle 2 lines. This is the single biggest reason generic international OCR models underperform here. |
| Plate grammar | Two province digits, then a series of one or two characters whose second may be a letter **or a digit**, then four or five digits. Lengths 7, 8 and 9 are the only legal ones. The five printed forms are below. | The validation regex is `^(\d{2})([A-Z][A-Z0-9]??)(\d{4,5})$`. Store both `plate_text` (display) and `plate_norm` (`51K12345`). |
| Province code | Leading two digits, valid range roughly 11–99 with gaps | A code outside the valid set is strong evidence of an OCR error — use it to trigger a re-read rather than to reject the car. |
| Plate colours | White/black = private; yellow/black = commercial; blue/white = government; red/white = military | The background colour is a **free extra feature** — a cheap HSV classification of the plate crop gives you `plate_bg_class` with near-zero cost, and it is a nice addition to the report. |
| Separator rendering | The dot and dash are printed inconsistently and sometimes omitted | Strip all separators in `plate_norm`; reconstruct them for display from the known format. |
| Physical size | Long plate approx. 470 × 110 mm | Drives the camera/lens choice — see §7. |

Every plate in scope, one-line or two-line, car or motorbike, reduces to one string:

| Printed form | Example | `plate_norm` | Length | Display (`plate_text`) |
|---|---|---|---|---|
| `NN-AA` / `NNN.NN` | `51AB-123.45` | `51AB12345` | 9 | `51AB-123.45` |
| `NN-A` / `NNN.NN` | `51K-123.45` | `51K12345` | 8 | `51K-123.45` |
| `NN-AA` / `NNNN` | `51AB-1234` | `51AB1234` | 8 | `51AB-1234` |
| `NN-A` / `NNNN` | `51K-1234` | `51K1234` | 7 | `51K-1234` |
| one line, series letter + digit | `59-F1 234.56` | `59F123456` | 9 | `59F1-234.56` |

The regex matches the series' second character lazily, so a string that reads both ways is taken as one series letter and five digits.

### 2.1 Post-OCR correction

Build a two-stage corrector. It is cheap and it is worth several accuracy points.

**Stage 1 — positional confusion mapping, only where every legal reading agrees.** Counting from 0, indexes 0 and 1 are digits and index 2 is a letter on every legal plate. After that it depends on the length:

```
len 7  →  [0,1] digit   [2] letter   [3..6] digit
len 8  →  [0,1] digit   [2] letter   [3] LEAVE   [4..7] digit
len 9  →  [0,1] digit   [2] letter   [3] LEAVE   [4..8] digit
```

Index 3 is a free position. At length 8 it is a digit in `51K12345` and a letter in `51AB1234`, both car plates; at length 9, a digit in `59F123456` and a letter in `59AB23456`, both motorbike plates. Knowing the vehicle class does not help, so at length 8 or 9 index 3 is never rewritten. At the positions every reading agrees on, apply the confusion map *directionally*:

| At a digit position, if OCR said | replace with |
|---|---|
| `O`, `Q`, `D` | `0` |
| `I`, `L` | `1` |
| `Z` | `2` |
| `S` | `5` |
| `G` | `6` |
| `T` | `7` |
| `B` | `8` |

| At a letter position, if OCR said | replace with |
|---|---|
| `0` | `D` |
| `1` | `L` |
| `2` | `Z` |
| `5` | `S` |
| `6` | `G` |
| `7` | `T` |
| `8` | `B` |

**Why the rule is this narrow.** The corrector used to infer the series length from the plate's length, and it mangled valid plates without raising an error, because the corrupted plate still validated:
- `59-F1 234.56` → `59F123456` became `59FL23456`: the series digit was forced to a letter.
- `51AB-1234` → `51AB1234` became `51A81234`: the series letter was forced to a digit.

The narrow rule leaves all five forms of §2 untouched and still fixes genuine confusions at the determined positions: `5IK12345` → `51K12345`, `59F1Z3456` → `59F123456`, `29X1234S6` → `29X123456`.

Comparing two reads of one vehicle is a different question. `plates_match` (FR-4.5) accepts two reads that differ only at index 3, by a known confusion pair such as `B`/`8` or `1`/`L`: they are one plate read twice. That tolerance lives in the comparison and never in the corrector, because a single read cannot tell which side is right.

**Stage 2 — whitelist validation.** Compile the allowed province codes and the allowed series letters from the current registration regulation into a lookup table, and reject/repair candidates outside it. Do this once, store it as a JSON asset in `ml/assets/vn_plate_rules.json`, and cite the regulation in the report.

**Do not skip Stage 1.** Character-level OCR errors on plates are overwhelmingly within-shape confusions, and a purely positional rule fixes most of them without any model retraining.

---

## 3. Survey of existing solutions

Everything below was checked for this project; the verdicts are in §4.

### 3.1 Plate detection + OCR frameworks (general)

| Project | What it gives you | Licence | Assessment for this project |
|---|---|---|---|
| [**fast-alpr**](https://github.com/ankandrew/fast-alpr) | End-to-end ALPR framework: `yolo-v9-t-384-license-plate-end2end` detector + `cct-xs-v2-global-model` OCR, all ONNX, backends for CPU / CUDA / OpenVINO / DirectML | MIT | **Best starting point.** ONNX everywhere means one export path from your laptop to a Pi to a Jetson. The detector generalises well to Vietnamese plates out of the box. Its global OCR model is trained on a fixed plate alphabet and a max length — it does *not* natively understand a 2-line square plate, so you feed it two crops. |
| [**fast-plate-ocr**](https://github.com/ankandrew/fast-plate-ocr) | The OCR half alone, plus a **training pipeline to fine-tune on your own alphabet** | MIT | This is the important part: you can retrain the same lightweight architecture on Vietnamese plate crops with your own character set. Cheap, fast, and it is a legitimate "own contribution" for the report. |
| [**OpenALPR**](https://github.com/openalpr/openalpr) | Classic non-DL pipeline with per-country configs | AGPL-3.0 | Skip. AGPL is awkward, the project is largely dormant, and its accuracy is well below modern DL on Vietnamese plates. |
| **PaddleOCR** | Strong general text recogniser (`PP-OCRv4/v5`) | Apache-2.0 | Good fallback recogniser. Heavier than fast-plate-ocr; needs a plate-specific fine-tune to beat it. Useful as a *second opinion* in an ensemble if you have accuracy problems. |
| **EasyOCR / Tesseract** | Generic OCR | Apache-2.0 | Do not use as the primary. On tight plate crops with stylised fonts they are markedly worse than a plate-specific model. Fine as a baseline row in your comparison table. |

### 3.2 Vietnamese-specific repositories

| Project | Approach | Assessment |
|---|---|---|
| [**trungdinh22/License-Plate-Recognition**](https://github.com/trungdinh22/License-Plate-Recognition) | YOLOv5 for plate detection + **YOLOv5 for character detection**; explicitly handles both 1-line and 2-line Vietnamese plates; pretrained weights included; ~15–20 fps with one plate in frame | **The most directly relevant reference.** The character-detection idea (treat each character as an object, then sort geometrically into lines) is exactly the right approach for 2-line square plates. Its weakness is YOLOv5 (older, slower to export cleanly) and **no stated licence** — so treat it as an *architectural reference to reimplement on YOLO11*, not as a dependency you ship. |
| [**NMThanh123/License-Plate-Recognition**](https://github.com/NMThanh123/License-Plate-Recognition) | YOLOv8 detection + PaddleOCR extraction | Useful comparison point for the "detector + generic OCR" branch. Confirms the approach works but inherits PaddleOCR's 2-line weakness. |
| [**winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano**](https://github.com/winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano) | Full Jetson deployment with dataset notes | Read the dataset documentation even if you do not use the code — it tells you what a realistic Vietnamese plate dataset looks like. |
| [**cnmeow/Vietnamese-License-Plate-Recognition**](https://github.com/cnmeow/Vietnamese-License-Plate-Recognition) | YOLO + web front end | Reference for the demo UI only. |

### 3.3 Datasets you can start from

| Dataset | Content | Use |
|---|---|---|
| [Roboflow — Vietnam license-plate](https://universe.roboflow.com/tran-ngoc-xuan-tin-k15-hcm-dpuid/vietnam-license-plate-h8t3n) | Annotated VN plates, exportable in YOLO format | Bootstrap the plate detector |
| [Kaggle — Vietnam License Plate Segment](https://www.kaggle.com/datasets/duydieunguyen/licenseplates) | VN plate crops/segments | OCR pretraining |
| Your own gate captures | The only data from *your* camera, *your* angle, *your* lighting | **The highest-value dataset you will have.** Budget 2 sessions of ~500 images each. |

**The single most useful thing you can do for plate accuracy is collect 500–1 000 images from the actual installed camera and fine-tune on them.** Domain shift (mounting angle, lens, lighting, motion blur) costs more accuracy than any architecture choice at this scale.

### 3.4 Vehicle body-type models

| Option | Classes | Assessment |
|---|---|---|
| **COCO YOLO classes** (`car`, `bus`, `truck`, `motorcycle`) | 4, very coarse | Free, already running. Useless as a *type* classifier — every sedan, SUV and pickup is just `car`. Use it only as the vehicle *detector*. |
| [**NVIDIA VehicleTypeNet**](https://docs.nvidia.com/tao/tao-toolkit-archive/5.2.0/text/model_zoo/cv_models/vehicletypenet.html) | 6: coupe, sedan, SUV, van, large vehicle, truck | Purpose-built and pretrained, taxonomy nearly matches yours. **But:** it is designed to be cascaded with DashCamNet/TrafficCamNet inside the TAO/DeepStream ecosystem, which is a heavy dependency for a Pi-based project, and the model-card licence terms must be checked on NGC before academic use. Realistic verdict: good *baseline to cite*, awkward to *ship*. |
| **Fine-tune MobileNetV3-Small or YOLO11n-cls** on your own crops | Your 7 classes | **Recommended.** ~2 000–3 000 crops, 30 minutes on a free Colab GPU, exports to ONNX, runs in ~5 ms. You control the taxonomy, and building it is a real contribution. |
| **Stanford Cars fine-tune** | 196 makes/models | Wrong problem. You want body type, not make/model, and the dataset's photographic style does not match gate-camera imagery. |

### 3.5 Vehicle colour models

| Option | Assessment |
|---|---|
| **Rule-based HSV/Lab + k-means** | ~85–90 % achievable, zero training, fully explainable, ~2 ms. See §5. |
| [**VCoR dataset**](https://www.kaggle.com/datasets/landrykezebou/vcor-vehicle-color-recognition-dataset) (15 colour classes, ~10 k images) | The standard public dataset for training a colour CNN. Good target for the "improved" variant. |
| [**UFPR-VCR**](https://github.com/lima001/ufpr-vcr-dataset) (10 039 images, real-world: frontal/rear, occlusion, night) | **Better than VCoR for this project** because it explicitly includes night scenes and partial occlusion — which is exactly where your rule-based method will fail. |
| Various small GitHub colour CNNs | Mostly toy repos trained on clean product photos. Do not inherit weights; borrow the idea only. |

---

## 4. Build vs reuse — the verdict

The question you asked was whether to build your own models or use what exists. The answer differs per component, and it is worth being explicit about it in your report, because "we reused everything" and "we built everything" are both weak answers.

| Component | Verdict | What you reuse | What you build | Effort |
|---|---|---|---|---|
| **Vehicle detection** | **Reuse as-is** | YOLO11n COCO weights | Nothing | 0 h |
| **Plate detection** | **Reuse + fine-tune** | `fast-alpr` YOLOv9-t plate detector, or YOLO11n | Fine-tune on ~800 of your own gate images | 3–4 h |
| **Plate OCR** | **⭐ Build (fine-tune) — spend your effort here** | `fast-plate-ocr` training pipeline, or the character-detection architecture from `trungdinh22` reimplemented on YOLO11n | A Vietnamese-alphabet OCR model that handles 1-line *and* 2-line plates, plus the positional confusion corrector of §2.1 | 12–16 h |
| **Body type** | **Build (fine-tune a head)** | MobileNetV3-S / YOLO11n-cls ImageNet weights | 7-class head on ~2 500 self-labelled crops | 6–8 h |
| **Colour** | **Build rule-based, then compare against a CNN** | VCoR / UFPR-VCR for the CNN variant | HSV/Lab ROI method (§5), then a small CNN; report both | 4 h + 6 h |
| **Slot occupancy** | **Reuse detector + build the logic** | YOLO11n-seg COCO weights | Polygon fill-ratio + hysteresis state machine (doc `04`) | 8 h |

What was built differs from this recommendation in places; see §9.

**Reasoning behind "spend your effort on OCR".**

1. It is the component where off-the-shelf models are genuinely weakest for your domain. Global plate-OCR models assume a single line of text with a fixed maximum length; the Vietnamese square plate breaks that assumption structurally, not marginally.
2. It is the component with the highest downstream cost of failure — a wrong plate corrupts a session record, and the exit mismatch check turns a 1 % OCR error into a 1 % rate of falsely-detained drivers.
3. It is the most defensible contribution in a report. "We fine-tuned an OCR model for the two Vietnamese plate layouts and added a positional format-constrained corrector, improving plate-level accuracy from X % to Y %" is a result. "We called a library" is not.

**Reasoning behind "do not build a colour CNN first".** The rule-based method reaches ~85–90 % in an afternoon and is explainable — you can show *why* a car was called silver. Build it first, measure it, *then* train the CNN and show the delta. That ordering gives you a comparison chapter for free. Building the CNN first gives you one number and no insight.

### 4.1 Recommended concrete stack

```
detector      : YOLO11n (COCO)                        → vehicle box
plate detector: YOLO11n fine-tuned, 1 class            → plate box
rectifier     : cv2.getPerspectiveTransform on the 4 corners
line splitter : aspect-ratio rule (w/h > 3.0 → 1 line, else 2 lines)
OCR           : fast-plate-ocr CCT fine-tuned on VN alphabet
                (fallback / second opinion: PaddleOCR PP-OCRv4)
corrector     : positional confusion map + province/series whitelist
type          : MobileNetV3-Small, 7 classes, 224×224
colour        : HSV/Lab ROI + k-means, 11 classes  (v1)
                MobileNetV3-Small on UFPR-VCR       (v2, for comparison)
export        : ONNX for everything; TensorRT only if you go Jetson
```

The stack plan 4 actually built is in §9.1.

---

## 5. Dominant colour extraction — the method

Do not run k-means on the whole vehicle bounding box. It will return black or grey almost every time, because the box contains tyres, shadow, windows, grille and background.

**Step 1 — ROI selection.** From the vehicle box `(x, y, w, h)`, take the region:
- horizontally: the central 60 % (`x + 0.2w` to `x + 0.8w`)
- vertically: `y + 0.45h` to `y + 0.70h` for a front or a rear view (below the glass), and `y + 0.25h` to `y + 0.55h` for a side view
- then **subtract** the plate bounding box.

This ROI is mostly body paint. Until 2026-12-24 the front band was 0.15 to 0.45 and the rear band 0.10 to 0.35. Those are the windscreen and the rear window, which show the sky: 107 of 439 hand-labelled cars read as blue and were not, against 15 now (`ml/reports/2026-12-24-colour-roi.md`).

**Step 2 — white balance.** Apply gray-world or Shades-of-Gray normalisation. Skipping this is the number-one cause of "every car is beige at night under sodium lights". Log the pre- and post-correction result for the report; it is a good figure.

**Step 3 — cluster.** Convert to CIELAB. Run k-means with `k = 3`. Take the cluster with the largest population that is not a specular highlight (`L* > 95`) and not a shadow (`L* < 10`). Highlights and shadows are small: when more than 15 % of the ROI is beyond one of these limits it is the paint, white in the sun or black, and it stays in.

**Step 4 — name it.** Decide achromatic vs chromatic first, because that is where the errors are:

```
convert the cluster centre to HSV
if V < 0.22            → black
elif S < 0.18:
    if V > 0.80        → white
    elif V > 0.55      → silver
    else               → grey
else:                                      # chromatic
    map H to a named hue bin:
      H <  15 or H >= 345 → red
      15 ≤ H <  45        → orange   (check S,V: low V → brown_beige)
      45 ≤ H <  70        → yellow
      70 ≤ H < 165        → green
      165 ≤ H < 260       → blue
      260 ≤ H < 345       → red/purple → red
```

**Step 5 — calibrate.** The thresholds above are a starting point, not gospel. Label 200 images from your own camera, grid-search the four achromatic thresholds (`0.22`, `0.18`, `0.80`, `0.55`) to maximise accuracy, and **report the tuned values**. The silver/white/grey boundary is where essentially all your error will live, and tuning it on your own data is worth 5–10 points.

**Step 6 — output.** Store both `color_name` (from the taxonomy) and `color_hex` (the actual cluster centre). The hex lets the dashboard render a real swatch, which looks far better than a coloured word and costs nothing.

---

## 6. RFID binding

### 6.1 Reader choice

| Option | Range | Fit |
|---|---|---|
| **MFRC522 (13.56 MHz, MIFARE)** | 3–5 cm | **Recommended.** The driver must present the card, which is exactly the "lấy thẻ" interaction your flow describes. ~2 USD, huge library support, works on ESP32 and Pi. |
| **PN532 (13.56 MHz)** | 5–7 cm | Slightly better range and NFC-phone support. Use if you want a phone-as-card demo. |
| **UHF EPC Gen2 (e.g. M6E-Nano, YRM1001)** | 1–5 m | Hands-free windshield tags — a genuinely nicer UX for a season-ticket holder, but ~10× the cost, needs antenna tuning, and reads *neighbouring lanes* if you do not control the power. Keep as a documented Phase-2 upgrade, not Phase 1. |

Design the reader behind an interface so swapping HF for UHF is a driver change, not a redesign:

```python
class CardReader(Protocol):
    def poll(self) -> str | None: ...   # returns hex UID or None
```

### 6.2 The binding protocol

```
1. the vehicle is seen, in one of two ways:
      - gate_node reads it and publishes  entry.detected  { gate_id, plate,
        plate_conf, type, color, image_refs, ts }
      - the gate's camera posts its photo with an event_id (doc 06 §6.1); the
        backend's recognizer reads it, and the answer carries the session_id
2. backend creates session status=PENDING, class = the lane's class
      - no free bay of the lane's class          → ABANDONED, rejected_full alert
      - a gate camera's second photo of the vehicle that went in here within the
        last 30 s (the same readable plate)      → no second session
3. gate_node polls the reader for up to 60 s
4. on UID read, gate_node publishes  entry.card  { gate_id, card_uid, ts,
                                                   session_id when the node knows it }
5. at a gate whose camera sends photos, the card event first waits, at most 20 s
   in all: always for a photo that is being read, and up to 5 s for one that has not
   begun, unless the card will be refused below or the lane's class is full.
   Then backend validates, in this order:
      - card is blocked or lost                  → CARD_BLOCKED
      - card_uid is in an OPEN session           → DUPLICATE_CARD
      - no free bay of the lane's class          → LOT_FULL
      - the PENDING session to bind: the one named, else the newest PENDING
        capture at this gate within 60 s (a real one before a simulated one for a
        real card event; at a gate whose camera sends photos, a good one before a
        newer one that was not analysed), else a new session with no plate
6. backend sets status=OPEN, entry_ts = the card event's ts, and stores the
   card's kind and, for a registered tag, the tag's plate
7. registered tag whose plate does not match the entry plate (plates_match)
      → mismatch_flag, needs_review, tag_vehicle_mismatch alert; carry on
   another vehicle inside on the same plate
      → needs_review, duplicate_plate alert, both held at their exits until an
        operator has checked them (FR-4.14); carry on
8. backend publishes gate cmd { action: "open" }
9. gate_node raises the barrier
```

**Why the session ID travels with the card event, when it can.** Without it, two vehicles arriving 4 s apart at one lane could have their cards crossed; carrying `session_id` makes the binding explicit rather than inferred from timing. The answer to a posted photo carries that id. An MQTT publish has no reply, so a node that publishes `entry.detected` often cannot know it. Without an id the backend binds the newest PENDING capture at that same gate within the 60 s window, or the next-newest if that one was retired a moment before.

**Whose photo it is.** A camera may take several photos of one vehicle, and the next driver must not get the plate of the vehicle before. At a gate whose camera sends photos the backend therefore follows four rules:
- When a card opens a session, the older photos that still wait at that gate are retired, and so is a newer one with the same readable plate, or one from before the tap that was not analysed.
- A photo that comes within 30 s after a vehicle went in and shows that vehicle's plate makes no session. It is kept in the history.
- When the waiting photo may be of the vehicle before, the tap waits up to 5 s for a newer one. It may be when its plate is the same, when one of the two could not be read, or when it began within 5 s after that vehicle's tap. Only a photo from before the tap can be of the vehicle before: one that began after the tap is of the vehicle that tapped, so the tap waits no longer.
- When the newest waiting photo was not analysed, the newest one that was takes its place, unless that may be of the vehicle before. A photo whose plate staff typed before the tap counts as analysed.

Real and simulated events are kept apart in all four, so a photo that an admin sends to a gate never takes the place of a driver's own.

**At the exit** the tap waits in the same way: while there is no photo, when the photo was not analysed, and when it does not show the plate the card expects. If no better photo comes, the tap is judged on what is there (FR-4.5).

How long the driver takes does not matter there. A photo counts for 120 s, but the gate's newest one that belongs to no session counts however old it is, at a gate whose camera sends photos. Otherwise a driver whose plate was read as wrong could wait until the photo is forgotten, and leave as if the camera were dead. The price is a photo that is left over, for example from a vehicle that backed out: when the next vehicle's own photo does not come, that vehicle is judged on it and most likely held. The alert then says how old the photo is.

**Idempotency.** Every event carries a client-generated `event_id` (UUIDv7). The backend deduplicates on it. This matters because MQTT QoS 1 is *at-least-once* — a redelivered card event must not open a second session.

**Guest cards and registered tags.** A guest card is dispensed at the entry and collected at the exit; it identifies nothing but the session. A registered tag is bound to one vehicle (FR-2.6), as a student card is, and stays with its owner. Tapping it tells the backend which plate to expect, which turns ANPR from identification into verification: at the entry a mismatch is flagged and the barrier still opens (FR-2.7); at the exit the plate is compared under FR-4.5, with the entry plate or, when none was read, with the tag's plate, and a mismatch holds the barrier. Both kinds use the same readers and the same session table, and the session stores the card's kind and the tag's plate as they were at entry (FR-4.9).

---

## 7. Camera and mounting for the gate

| Parameter | Recommendation | Reason |
|---|---|---|
| Resolution | 2 MP (1920×1080) minimum | You need ≥ 100 px across the plate width for reliable OCR. |
| Plate pixel width | Target 120–160 px | At 1920 px horizontal FoV and a 470 mm plate, this means the horizontal field of view at the plate should be ~1.4–1.9 m. |
| Distance | 3–5 m from the stop line | |
| Lens | ~6 mm on a 1/2.8" sensor, or a varifocal 2.8–12 mm | Varifocal lets you tune the FoV on site; fixed lenses force you to move the pole. |
| Mounting height | 1.0–1.5 m (plate height) | Aim for **≤ 30° horizontal and ≤ 30° vertical incidence** to the plate. Beyond that, perspective distortion and reduced effective resolution start costing accuracy. |
| Shutter | Fixed short exposure (1/500 s or faster), manual mode | Auto-exposure hunts and produces motion blur; blur is the top cause of OCR failure at gates. |
| IR | IR-cut filter + IR illuminator | Plates are retroreflective — an IR illuminator makes them glow at night, which is genuinely easier to read than in daylight. |
| Angle to the sun | Do not point the camera east or west along the approach | Direct low sun into the lens is unrecoverable. |

Practical note: mount a second, wider camera capturing the whole vehicle if the plate camera's FoV is too tight for good type/colour extraction. One tight camera for the plate + one wide camera for the vehicle is a cleaner design than one compromise camera, and it costs ~25 USD.

Doc `08` compares the gate camera options for the lot's four lanes, prices them, and puts the models on one inference node shared by all four lanes. Where the two differ on hardware, doc `08` is the later decision.

---

## 8. Training and evaluation plan

| Model | Data | Split | Metric | Target |
|---|---|---|---|---|
| Plate detector | 800 own + 1 500 public | 70/15/15 | mAP@0.5 | ≥ 0.95 |
| Plate OCR | 3 000 plate crops (own + public + augmented) | 70/15/15 | plate-level exact match, char-level accuracy | ≥ 92 % / ≥ 98 % |
| Body type | 2 500 vehicle crops, 7 classes | 70/15/15 | top-1, per-class F1 | ≥ 85 % |
| Colour v1 (rules) | 200 labelled | — (tuning set) + 200 held-out | accuracy, confusion matrix | ≥ 85 % |
| Colour v2 (CNN) | UFPR-VCR + own | standard | accuracy | report the delta vs v1 |

**Augmentations that matter for gate imagery:** motion blur, JPEG compression, brightness/contrast jitter, small rotation (±7°), perspective warp, rain/glare overlay, and **night simulation** (reduce V, add colour cast, add sensor noise). Standard flip augmentation is *harmful* for plate OCR — mirrored characters are not a thing.

**Report these, not just the headline number:**
- Accuracy split by day / night / rain.
- Accuracy split by 1-line vs 2-line plate. (This is where you demonstrate the value of your OCR work.)
- The confusion matrix over character classes, so you can show the confusion-corrector's effect.
- Latency on the actual edge device, not on your laptop.
- The failure gallery: 20 images the system got wrong, with a sentence each. Examiners like this more than a table.

---

## 9. What plans 4 and 5 built

Plan 4 (`docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md`, built in plans 4b to 4d, November 2026) built the recognition module before any gate camera exists: an admin uploads a photo and the platform reads it, and an upload can be sent to a gate as if its camera had captured it. Sections 1 to 8 above are the recommendation it started from. This section records where the build differs, what it measured, and what it has not measured yet. §9.6 is about the checks at the gates, which plan 5 added in December 2026.

### 9.1 Built against §4

| Component | §4 recommended | Built | Why |
|---|---|---|---|
| Vehicle detection | YOLO11n COCO | YOLO11s COCO; `car`, `bus` and `truck` are class car, `motorcycle` is class motorbike; the five largest vehicles are kept | Plan 4b's choice; the whole pipeline stays within the latency budget (§9.2) |
| Plate detection | `fast-alpr` detector, fine-tuned on own gate images | The `fast-alpr` YOLOv9-t plate detector from open-image-models, as published | There are no gate images to fine-tune on yet |
| Plate OCR | A fine-tuned OCR for 1-line and 2-line plates | A YOLO11n character detector, the `trungdinh22` approach: each character is an object, characters are grouped into one or two rows by their vertical centres, then the corrector of §2.1 runs | It reads 2-line plates structurally, which is where off-the-shelf OCR is weakest |
| Body type | A fine-tuned MobileNetV3 head, 7 classes | A frozen SigLIP 2 base encoder and a logistic-regression head over five car types (`sedan`, `suv_crossover`, `hatchback`, `pickup`, `van_minibus`); `other` below a calibrated probability; `truck` from the vehicle detector unless the head says `pickup` or `van_minibus` with p ≥ 0.85 | The same embedding serves appearance matching at the exit; no public source labels trucks |
| Colour | The rules of §5, then a CNN to compare | The rules of §5 only, except that a motorbike's colour is taken from the lower part of its box, below the rider. The level is capped at medium for every motorbike (the rider's clothing is the usual wrong answer) and for any vehicle that fills more than 85 % of the image (white balance can grey a close-up) | The CNN waits for labelled data; so does the grid search of §5 step 5 |

A motorbike is classified only as a motorbike (the user's decision R2): `scooter`, `underbone`, `manual_moto`, `big_bike` and `electric_moto` stay in the taxonomy of doc `02` §4.1, unused.

### 9.2 Results on public test splits

Every figure here was measured on a public test split, not on gate images. FR-3.1's 92 % is about real gate images, daytime, and has not been measured; nothing here meets it or claims to. The reports are in `ml/reports/`.

- **Plate OCR** (`2026-11-24-plate-ocr.md`): the character detector reads 172 of 183 test plates exactly (94.0 %, 95 % interval 89.6–96.6 %), against the `fast-plate-ocr` global model's 169 (92.3 %). On 2-line plates it reads 157 of 165 against 151; on 1-line plates 15 of 18 against 18 of 18, on only 18 plates. The intervals overlap.
- **Body type** (`2026-11-24-body-type.md`): 98.2 % top-1 over the five types (2394 of 2438), against the zero-shot baseline's 90.2 %. The figure is optimistic: 92 % of the test split is Stanford Cars, web photos rather than phone or gate images.
- **Latency** (`2026-11-25-export.md`, re-measured in the container on 2026-11-26): p95 950 ms for a 1080p image and 1116 ms for a 12 MP photo, on the host CPU, against budgets of 1.5 s and 3 s.

### 9.3 Quality checks and levels

The recognizer measures and the backend judges, so a threshold changes in Settings without a restart and old results can be judged again. Seven measurements: plate width, sharpness (the variance of the Laplacian), brightness (mean V and the blown-out fraction), the tilt of the character rows, whether the vehicle box touches the image edge, the vehicle's share of the image, and the image's short side. The starting thresholds, set from the 1,882 real plate regions of the training and validation data: plate width warns below 100 px and fails below 60 px; sharpness warns below 750 and fails below 300; mean brightness warns below 0.40 and fails below 0.25; glare warns above 0.35 and fails above 0.60; tilt warns above 10° and fails above 15° on a 2-line plate and 20° on a 1-line plate.

A field is **high** when its score is at or above the high threshold (0.85 for the plate) and no relevant check failed; **low** when the score is below the read threshold (0.70), the plate grammar is invalid, or a relevant check failed; **medium** otherwise. A plate is **readable**, the term the exit decision uses, when it was found, is valid after correction, has a confidence at or above the read threshold, and no plate check failed. At a gate it must also be on a vehicle, and be the only number in the picture (§9.6).

### 9.4 Measured confidence

Every confirmed upload is labelled data. A gate camera's photos can be confirmed in the same way; they are counted and listed apart from the uploads, and the two are never added together. From the confirmed results the platform reports, per field, n, the accuracy and its Wilson 95 % interval; a reliability table over the confidence buckets 0–0.5, 0.5–0.7, 0.7–0.85, 0.85–0.95 and 0.95–1; the accuracy by quality status; and the confusion matrices. Each single result shows its bucket ("of N confirmed results at a similar confidence, K were right"), or "not enough data yet" below 20. The first real figure waits for the user's step of spec §10.5: at least 30 of their own phone photos, labelled and marked as phone photos. That figure still is not FR-3.1's, which needs gate images.

### 9.5 Licences

The vehicle and character detectors are trained with Ultralytics, which is AGPL-3.0. The `fast-plate-ocr` global model, used only as the baseline, was trained on CC-BY-NC-ND data. SigLIP 2 is Apache-2.0, and the plate detector is MIT. Both restrictions are acceptable for an academic pilot that redistributes nothing; each model's source and licence is recorded in `platform/recognizer/models/manifest.json`.

### 9.6 The checks at a gate

A gate judges a photo by the rules of FR-4.5, FR-4.11 and FR-4.16. The photo comes from the gate's own camera (FR-4.15) or is an upload that an admin sends to the gate (FR-4.10); both go through the same code.

**Which vehicle and which plate.** Only vehicles of the lane's class count, and only plates whose centre lies in the gate's `capture_zone`, or anywhere in the picture when none is set. A plate is on a vehicle when it lies inside the vehicle's box, with 5 % of the box added on each side. A plate on no such vehicle is unreadable (`plate_not_on_vehicle`): it may be a loose plate held up to the camera. An admin can turn this check off (`require_plate_on_vehicle`). The price: a loose plate is then accepted, no vehicle is chosen for it, and with nothing to compare the exit opens without a flag. Two different valid numbers are unreadable too (`several_plates`), because nothing tells which of them belongs to the card. The vehicle that is compared is the one that carries the plate, or, with no plate in the picture, the first one of the class: the recognizer lists vehicles by the size of their box times the detector's score.

**The vehicle check** compares that vehicle at the exit with the one at the entry. The first row that fits decides:

| The two vehicles | Verdict |
|---|---|
| No vehicle could be chosen in one of the photos, or only one side has a photo | `unknown` |
| A car and a motorbike | `mismatch` |
| The colours differ and the body types differ, both clearly | `mismatch` |
| Seen from different sides | The similarity is not used: `match` when the colour or the type agrees and neither clearly differs, else `uncertain` |
| Similarity below 0.70 (`appearance_low`) | `mismatch`; for two motorbikes `uncertain`, until `motorbike_similarity_hold` is on |
| Similarity 0.90 or more (`appearance_high`), and the colours do not clearly differ | `match` |
| Anything else | `uncertain` |

`mismatch` holds the barrier, and `uncertain` opens it and flags the session. `unknown` opens it like `match`, without a flag of its own.

The similarity is the cosine of the two SigLIP 2 embeddings (§9.1). A colour or a type that differs counts only when both reads are strong enough: 0.35 for a colour (`color_read`), 0.85 for a body type (`type_read`). White and silver, silver and grey, and grey and black are neighbours that change places with the light, so such a pair does not count as different. When neither side has a photo, only the types and colours that the gates' nodes sent are compared.

**What has been measured.** The tool `ml/spl_ml/eval/gate_pairs.py` gives pairs of photos to these same rules. Its latest report (`ml/reports/2026-12-24-gate-pairs-vtid2-new-colours.md`) uses 260 public roadside photos of 130 cars. Of 16,770 pairs of two different cars, 35.4 % would be held, 45.0 % would open with a warning, 18.0 % would pass unnoticed, and 1.5 % could not be compared. (Before the colour fix of 2026-12-24 it was 37.3, 47.8, 13.4 and 1.5 %: cars of one colour then often looked different by mistake.) So the check makes a swapped vehicle riskier for a thief; it does not stop every one.

**These are not gate photos.** The figures show roughly how the rules behave and decide nothing at a gate. They also say nothing about how often an honest driver would be held: most of the 130 pairs of the same car are one camera frame saved twice. The plates in these photos are blurred, and there is no motorbike among them. The motorbike hold therefore stays off until 130 pairs of the same motorbike have been measured (FR-4.18). `ml/README.md` says which photos to take and how to run the tool.

---

## Sources

- [ankandrew/fast-alpr — ALPR framework, ONNX, MIT](https://github.com/ankandrew/fast-alpr)
- [ankandrew/fast-plate-ocr — lightweight plate OCR + training pipeline](https://github.com/ankandrew/fast-plate-ocr)
- [trungdinh22/License-Plate-Recognition — Vietnamese 1-line and 2-line plates, YOLOv5 char detection](https://github.com/trungdinh22/License-Plate-Recognition)
- [NMThanh123/License-Plate-Recognition — YOLOv8 + PaddleOCR for Vietnamese plates](https://github.com/NMThanh123/License-Plate-Recognition)
- [winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano — dataset notes](https://github.com/winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano/blob/main/doc/dataset.md)
- [openalpr/openalpr — classic ALPR, AGPL](https://github.com/openalpr/openalpr)
- [NVIDIA VehicleTypeNet — 6-class vehicle type model](https://docs.nvidia.com/tao/tao-toolkit-archive/5.2.0/text/model_zoo/cv_models/vehicletypenet.html)
- [VCoR Vehicle Colour Recognition dataset (Kaggle)](https://www.kaggle.com/datasets/landrykezebou/vcor-vehicle-color-recognition-dataset)
- [lima001/UFPR-VCR-Dataset — 10 039 real-world vehicle colour images incl. night](https://github.com/lima001/ufpr-vcr-dataset)
- [Roboflow — Vietnam license-plate dataset](https://universe.roboflow.com/tran-ngoc-xuan-tin-k15-hcm-dpuid/vietnam-license-plate-h8t3n)
- [Kaggle — Vietnam License Plate Segment dataset](https://www.kaggle.com/datasets/duydieunguyen/licenseplates)
- [Vehicle registration plates of Vietnam — formats and colours](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Vietnam)
- [Quy định về biển số xe từ 15/8/2023 (TT 24/2023/TT-BCA)](https://thuvienphapluat.vn/chinh-sach-phap-luat-moi/vn/iThong/51902/quy-dinh-ve-bien-so-xe-tu-ngay-15-8-2023)

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §5) | §2, §2.1, §6.2, §7 | Motorbike plates (the series digit of `59-F1 234.56`), the plate grammar and its five forms. The corrector fixes only the positions every legal reading agrees on, after the old rule was found mangling valid car and motorbike plates (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §4.2–§4.4). The binding protocol gains lost cards, capacity per class and the registered-tag check. §7 points at doc `08`. |
| 2026-11-29 | 4e (`docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §11) | §4, §4.1, §9 | What plan 4 built against §4's recommendation: a YOLO11n character detector for the plate, SigLIP 2 with a small head for the car body type, and the colour rules capped at medium for motorbikes, with no motorbike subtypes (the user's decision R2). §9 also gives the public-split results, which do not measure FR-3.1, the quality checks and their thresholds, how confidence is measured from confirmed uploads, and the licences. |
| 2026-12-24 | 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`) | §4, §6.2, §9, §9.3, §9.4, §9.6 | The binding protocol gains the photo a gate's camera posts, the tap that waits for it, and the rules that keep one vehicle's photo from the next; the photo route answers with the session id, which an MQTT publish cannot. §9.6 is new: how a gate chooses the vehicle and the plate, the vehicle check with its thresholds, and the first report on public car photos. Gate photos are counted apart from uploads (§9.4). |
| 2026-12-24 | Colour fix (`ml/reports/2026-12-24-colour-roi.md`) | §5, §9 | The front and rear bands moved below the glass, and very bright or very dark pixels stay when they are the paint. Before, many cars read as blue because the windows show the sky. The check of the vehicles was measured again. |
| 2026-12-24 | After 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md` §17) | §6.2 | A card tapped long after the exit photo is judged on that photo. Until then a tap more than 120 s after it counted as a camera outage and opened the barrier. The user chose the rule. |
