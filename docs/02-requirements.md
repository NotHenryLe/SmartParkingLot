# 02 — Requirements Specification

Requirement IDs are stable and are referenced from every other document and from the implementation guide (`06`).

- **FR** = functional requirement
- **NFR** = non-functional requirement
- **CON** = constraint
- Priority: **M** = must (graded), **S** = should, **C** = could

Two scales appear below. **The lot** is what the platform runs: 60 bays (50 motorbike, 10 car) in seven zones (five motorbike fingers of ten bays, two car rows of five), four gate lanes. **The pilot** is what is built physically for the comparison study: finger M1, ten motorbike bays, with the motorbike entry and exit lanes (doc `07`).

---

## 1. Traceability to the supervisor's requirements

| Supervisor requirement (VN) | Covered by |
|---|---|
| Khảo sát kiến trúc tổng thể hệ thống và thiết kế trạm barrier ra vào tích hợp camera và đầu đọc thẻ RFID | FR-1.x, FR-2.x, doc `01` |
| Xây dựng khối nhận dạng phương tiện: biển số, kiểu xe, màu chủ đạo; ghi nhận và liên kết dữ liệu ra vào với mã thẻ RFID | FR-3.x (including the uploads and measured accuracy of FR-3.11–3.13), FR-4.x (including the exit decision of FR-4.5 and FR-4.10–4.18), doc `03` |
| Giám sát ô đỗ bằng cảm biến siêu âm và giải pháp nâng cao bằng camera + học sâu | FR-5.x (camera), FR-6.x (ultrasonic), doc `04` |
| Nền tảng IoT lưu trữ dữ liệu và dashboard trực quan (ô trống/đầy, lịch sử ra vào) | FR-7.x, FR-8.x, FR-9.x, doc `06` |
| Kiểm thử, đánh giá và so sánh hai giải pháp trên độ chính xác, chi phí, khả năng mở rộng, độ tin cậy | FR-10.x, doc `04` §7 |

---

## 2. FR-1 — Barrier station (physical + control)

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-1.1 | The entry station shall detect vehicle presence before capture | M | Presence signal is stable for ≥ 300 ms before the capture burst fires; no capture triggered by a pedestrian passing at 1 m/s |
| FR-1.2 | The station shall raise/lower a barrier arm under software command | M | `POST /api/v1/gates/{id}/open` raises the arm within 500 ms |
| FR-1.3 | The barrier shall auto-close after pass-through, or after a 15 s timeout | M | Arm returns to closed in both cases; each close is logged with its cause |
| FR-1.4 | An operator shall be able to force-open/force-close from the dashboard | M | Action succeeds within 1 s and writes an `audit_log` row with the operator identity |
| FR-1.5 | The barrier shall never be blocked by a failed model inference | M | With the ANPR service stopped, a card tap still opens the barrier and creates a session with `plate = UNKNOWN`; at an exit two cases keep the barrier closed without a capture (FR-4.5): another vehicle is held there and nobody has answered for it, or this vehicle's plate is already inside and it has not been checked |
| FR-1.6 | The station shall expose local status indication (traffic light / buzzer) | S | Green on open, red on closed/full, distinct buzzer on reject |
| FR-1.7 | The exit station shall implement the exit flow of `01` §4.5 | M | Card lookup → plate and vehicle check (FR-4.5) → fee → close session → open |
| FR-1.8 | Each gate lane shall admit one vehicle class, and the lane, not the type classifier, shall set the session's class | M | A session's `vehicle_class` equals its entry lane's, whatever the classifier said |
| FR-1.9 | Entry shall be refused when the lane's class has no free bay | M | Checked when the capture arrives (the PENDING session is abandoned) and again when the card is read (rejected `LOT_FULL`), with a `rejected_full` alert either way; a class with no active bays counts as full |

## 3. FR-2 — RFID

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-2.1 | The reader shall read a card UID and publish it within 500 ms of presentation | M | Measured over 50 presentations, p95 < 500 ms |
| FR-2.2 | A card UID shall be bound to exactly one session at a time | M | Presenting a UID that is already in an OPEN session is rejected with `DUPLICATE_CARD` |
| FR-2.3 | Card inventory (issued / available / blocked / lost) shall be manageable from the dashboard | M | Admin can block a card or mark it lost; a blocked or lost card is rejected at entry with `CARD_BLOCKED` |
| FR-2.4 | An OPEN session older than 24 h shall raise a "card not returned" alert | S | A guest card gets the alert and is auto-blocked; a registered tag gets one alert per session and stays active |
| FR-2.5 | The card UID shall be stored hashed at rest if the card is a personal credential | C | Not required for anonymous visitor cards |
| FR-2.6 | A registered tag shall be bound to one vehicle, and a vehicle to at most one registered tag | M | A second binding is refused with 409; a tag cannot be rebound or unregistered while its session is open |
| FR-2.7 | At entry, a registered tag on a vehicle whose plate does not match the tag's shall be flagged for review, and the barrier shall still open | M | `mismatch_flag`, `needs_review` and a `tag_vehicle_mismatch` alert; the plates are compared with `plates_match` (FR-4.5, `03` §2.1) |

## 4. FR-3 — Vehicle recognition (plate, type, colour)

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-3.1 | The system shall detect and read Vietnamese car and motorbike plates, both 1-line (long) and 2-line (square), including the one-line motorbike form `59-F1 234.56` | M | ≥ 92 % exact-string accuracy on a held-out set of ≥ 300 real gate images, daytime |
| FR-3.2 | Character-level accuracy shall be reported separately from plate-level | M | Both figures in the evaluation report |
| FR-3.3 | Plate text shall be normalised and format-validated before storage, and normalisation shall never rewrite a position whose character class differs between legal readings (`03` §2.1) | M | Stored as `plate_norm` (uppercase, no separators) plus `plate_text` (display form `51K-123.45`) |
| FR-3.4 | A confidence score shall be stored with every read | M | `plate_conf ∈ [0,1]` present on every `detections` row |
| FR-3.5 | The system shall classify vehicle body type into a fixed taxonomy | M | Taxonomy of §4.1 below; ≥ 85 % top-1 on a held-out set |
| FR-3.6 | The system shall extract the dominant vehicle colour and map it to a named colour | M | ≥ 85 % agreement with human labelling on 200 daytime images |
| FR-3.7 | Recognition shall run at the edge and publish only results plus a cropped image reference, or, for a gate whose camera sends its photo (FR-4.15), in the platform's own recognizer | M | No continuous video leaves the gate node; a gate that sends photos sends one still per capture |
| FR-3.8 | Gate-side inference shall complete within 1.5 s of the presence trigger | M | p95 measured over 100 entries |
| FR-3.9 | The operator shall be able to correct a plate from the dashboard | M | Correction updates the session, is audited, and the original read is retained |
| FR-3.10 | Night-time performance shall be measured and reported, not assumed | S | Separate accuracy figure for ≥ 100 night images |
| FR-3.11 | An admin shall be able to upload a photo and have the plate, class, body type and colour read from it | M | The plate in display form with its line type; car or motorbike; a car's body type with its top three; the colour name and swatch; each with a confidence, a level (high, medium or low) and the image-quality checks behind the level, each with its measured value, threshold and a plain reason. JPEG, PNG and WebP up to 15 MB and 50 MP; stored without EXIF; no image leaves the machine |
| FR-3.12 | The accuracy of each recognition field shall be measured from confirmed uploads, with its uncertainty | M | Per field: n, accuracy and a Wilson 95 % interval; the plate's exact match and character accuracy, split 1-line and 2-line; a reliability table over the confidence buckets 0–0.5, 0.5–0.7, 0.7–0.85, 0.85–0.95 and 0.95–1; accuracy by image-quality status; confusion matrices for class, body type and colour; a model-version filter; under 20 results says "not enough data yet". A figure measured on phone photos is marked as such and never quoted as FR-3.1's |
| FR-3.13 | Confirmed uploads and gate photos shall be exportable as training data | S | `scripts/export_recognitions.py` writes vehicle and plate crops with their labels for `ml/`; a plate's character boxes are pseudo-labelled from the boxes stored with the analysis, under the model version recorded with it, where that reading equals the confirmed plate, and the rest are listed as needing boxes; the body-type and plate lists say which photo is an upload and which a gate camera's (`source`) |

### 4.1 Vehicle type taxonomy (fixed)

| Class | Types |
|---|---|
| Car | `sedan` · `suv_crossover` · `hatchback` · `pickup` · `van_minibus` · `truck` |
| Motorbike | `scooter` · `underbone` · `manual_moto` · `big_bike` · `electric_moto` |
| Either | `other` |

Twelve types. The lane sets the vehicle class (FR-1.8), so a type from the other class is a classifier error, not a reclassification. `other` is mandatory — it is what stops the model from confidently mislabelling a vehicle it has never seen, and it gives you a clean bucket for the report.

### 4.2 Colour taxonomy (fixed)

`white` · `black` · `silver` · `grey` · `red` · `blue` · `green` · `yellow` · `orange` · `brown_beige` · `other`

Eleven classes. Rationale in `03` §5: white/silver/grey/black are ~75 % of Vietnamese cars and are the *hardest* to separate, so they must be distinct classes, not merged.

## 5. FR-4 — Session recording and linking

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-4.1 | Every entry shall create a session record containing plate, type, colour, timestamp, gate, image references | M | Row exists in `sessions` within 1 s of the card bind |
| FR-4.2 | The session shall be bound to the RFID card UID presented at that entry | M | `sessions.card_uid` non-null for every OPEN session |
| FR-4.3 | A PENDING session with no card within 60 s shall become ABANDONED | M | Verified by test |
| FR-4.4 | Exit shall close the session by card UID and record `plate_out`, `exit_ts`, `duration`, `fee` | M | All fields populated on CLOSED sessions |
| FR-4.5 | The exit plate shall be compared with the expected plate: the entry plate when it was read or typed by staff, otherwise a registered tag's plate. A differing plate, or a plate that cannot be read on either side, shall hold the barrier until an operator releases it (FR-4.13). With no exit capture at all, the card shall open the barrier and the session shall be flagged, unless another vehicle is held at that gate and no operator has answered for it; the tap is then refused and the operator is told. Matching plates on clearly different vehicles shall hold the barrier; on vehicles that may differ they shall open it and flag the session (FR-4.11). A plate that another vehicle inside carries too shall hold it, also without a capture (FR-4.14) | M | The refusal of a tap without a capture, while another vehicle is held there and unanswered, comes before the eight rows: the tap is rejected with `VEHICLE_HELD`, changes nothing in its session, and raises a `card_while_held` alert that names the held vehicle. The eight rows of the exit decision, checked in order (spec `2026-12-23-gate-anti-spoofing-5-design.md` §5.4): (1) readable plates that differ hold with `exit_hold_reason = plate_mismatch`; (2) a plate that another vehicle inside carries too holds with `duplicate_plate` until the vehicle has been checked, also without a capture; (3) no capture, or a capture that was not analysed (`inference_failed`), opens with `needs_review` and `exit_capture_missing`, and raises one `exit_camera_outage` alert per gate; (4) an unreadable entry plate with no tag to stand in, and (5) an unreadable exit plate, hold with `plate_unreadable`; (6) matching plates with an appearance of `mismatch` hold with `appearance_mismatch`; (7) with an appearance of `uncertain` they open with `needs_review` and a warning; (8) otherwise the barrier opens. Plates compared with `plates_match`; three unreadable captures in a row at one gate, or 5 of its last 10, raise `gate_unreadable_streak` |
| FR-4.6 | Sessions shall be soft-linked to a slot per `01` §5.3 | S | `slot_id` and `link_confidence` populated where determinable |
| FR-4.7 | Full entry/exit history shall be queryable and exportable | M | Filter by date range, plate, card, type, colour, flag; CSV export |
| FR-4.8 | Each vehicle class shall have exactly one active fee policy, editable by an admin | M | Motorbike: the four tiers of the motorbike-lot design (base, night, curfew overtime, overnight flat) and its ten example rows; car: an explicit zero. A policy whose overnight fee is not more than the most a same-day stay can cost is refused |
| FR-4.9 | A session shall record its card's kind, a registered tag's plate and the tag check as they were at entry | M | Changing a tag's registration later does not change a past session; correcting `plate_in` recomputes the tag check |
| FR-4.10 | An analysed upload shall be sendable to a gate as if that gate's camera had captured it | S | The upload becomes a `GateEvent` through the same ingest path as a camera's; an optional card UID binds or closes the session at once; upload sessions are `sim = true` and never enter the vehicle registry; refused with 409 at a gate a simulator drives |
| FR-4.11 | The exit capture shall be compared with the entry capture of the same session by appearance | M | When both captures came through the recognizer, the verdict is `match`, `uncertain` or `mismatch` from their embeddings' similarity, the colours and a car's type; when the views differ the similarity is ignored. When neither did, only the types and colours that the gates' nodes sent are compared; when one did, the verdict is `unknown`. `mismatch` holds the barrier (`appearance_mismatch`) and `uncertain` flags the session. A low similarity between two motorbikes only flags, until an admin turns `motorbike_similarity_hold` on. The vehicle compared is the one its gate chose (FR-4.16) |
| FR-4.12 | An entry plate that cannot be read shall flag the session, and a plate typed by staff shall count as read | M | An unreadable entry sets `needs_review`, stores the plate's issues and raises an info alert (none for simulated entries); the barrier still opens (FR-1.5); a plate typed in the review queue, whatever its grammar, sets `plate_in_source = manual` and makes the entry readable; an empty one leaves it unreadable; the original read stays in `plate_in_original` (FR-3.9) |
| FR-4.13 | A held exit barrier shall open only by a release, which records who released the vehicle | M | `POST /api/v1/sessions/{id}/release` closes a held session with its fee, opens the exit barrier, and records the approver and the time on the session and in the audit log; 409 for a session that is not held; the mock and Unity release their own held vehicles after 60–120 s, recorded as released by the simulator; held vehicles are listed on the live overview and at the top of the review queue, the longest held first. The operator answers whether it is the right vehicle (FR-4.17); "wrong vehicle" keeps the barrier closed, and such a vehicle is then released only with a note |
| FR-4.14 | A plate that enters while a session with the same plate is still inside shall be reported at the entry, and shall hold both vehicles at their exits until an operator has checked them | M | The entry opens, one `duplicate_plate` alert names both sessions, and both are listed in the review queue; an exit before the check holds with `duplicate_plate`, also without a photo; a check frees that vehicle only. The case ends when both vehicles have been checked or released (`both_right`), when one is marked as the wrong vehicle (`copied_plate`; that one stays held), when a corrected plate no longer matches (`misread`), or when the session that is not in the lot is closed (`stale_session`), and it records which |
| FR-4.15 | A gate's camera shall be able to send its photo to the platform, which reads it with its own recognizer, and a card tap shall be judged on that photo | M | `POST /api/internal/gates/{id}/captures` with the gate's own token; the same `event_id` twice changes nothing; a photo not analysed within 5 s counts as `inference_failed`; a tap waits for a photo in progress and up to 5 s for one that has not begun, 20 s in all, then goes on without it; at an exit the gate's newest photo that belongs to no session is used however long before the tap it was taken; at a gate whose photos stop, a tap waits once, then an alert is open (`entry_camera_outage` or `exit_camera_outage`) and the next taps do not wait, except in two cases: at an exit with an unanswered hold a tap without a photo is refused and opens no outage alert, so each one waits unless such an alert is open there already; and at an entry whose camera stopped right after a good photo the alert comes one or two vehicles later; a second photo of a vehicle that went in within the last 30 s, with the same readable plate, makes no second session |
| FR-4.16 | At a gate, the vehicle and the plate shall be chosen by the lane's class and the gate's zone; a plate that is not on a vehicle, or two different numbers in the picture, shall count as unreadable | M | `plate_not_on_vehicle` and `several_plates` in the plate's issues; the same number twice is one plate, and only numbers with a valid plate format count; the zone is the gate's `capture_zone`, or the whole picture when none is set; an admin can turn the first check off (`require_plate_on_vehicle`); a loose plate is then accepted, and with no vehicle to compare the exit opens without a flag |
| FR-4.17 | An operator's answer about a held or flagged vehicle shall be recorded and counted | M | `right_vehicle` or `wrong_vehicle` with who and when; for a duplicate plate, the case's outcome; `GET /api/v1/recognitions/gate-checks` gives, per class and per check, how many were held or flagged, how many of the answered ones were the right vehicle, with a Wilson 95 % interval, and the median time a hold lasted; gate cameras and uploads are never added together, and simulated traffic is left out |
| FR-4.18 | How often the vehicle check is wrong shall be measured on photos of the same and of different vehicles before the check may hold motorbikes | S | `ml/` writes a report with the shipped rules; the motorbike hold may be turned on only when at least 130 pairs of the same motorbike give a 95 % interval of false holds that ends at or below 3 %; cars are held from the start, and the same line is confirmed with 130 car pairs before a real gate relies on the check |

FR-4.5 reverses part of decision B4 of plan 2b (`docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`), under which a missing plate was "an unknown, never a mismatch" so that a dirty camera would not strand every driver. Since plan 4 an unreadable plate holds the barrier and a person checks the vehicle (the user's rule R4), with two safeguards: a complete outage, with no capture at all, still opens the barrier as FR-1.5 requires, and the `gate_unreadable_streak` alert tells staff to check a camera that keeps failing. The first safeguard has two exceptions. A vehicle whose plate is already inside, and which nobody has checked, is held also without a capture: what was seen at the entry holds it, not a failed model (FR-4.14). And while a vehicle is held at an exit and no operator has answered for it, a card without a capture does not open that barrier, because the held vehicle's driver could otherwise tap a second card and leave. The price of the second is paid when the camera has really failed: the vehicles behind the held one wait for the operator.

## 6. FR-5 — Slot monitoring, camera solution (optional upgrade)

Since 2026-12-27 the zone cameras are an optional upgrade behind the boxes of §7 (doc `01` AD-9). These requirements bind a lot that installs it, and the pilot, which measures what it adds.

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-5.1 | One zone camera shall monitor one zone: a motorbike finger of 10 bays from straight overhead (nadir), or a car row of 5 bays obliquely | M | The lot's 60 bays covered by 7 cameras; the pilot's 10 by 1 |
| FR-5.2 | Slot regions shall be defined as polygons in image space, editable from the dashboard | M | Admin draws/edits polygons on a live frame; saved to DB; takes effect without restarting the node |
| FR-5.3 | Occupancy shall be computed as an area ratio, not a bounding-box hit test | M | `fill_ratio = area(vehicle_mask ∩ polygon) / area(polygon)`, stored per event |
| FR-5.4 | State transition shall use hysteresis and N-of-M confirmation | M | Occupied ≥ 0.45, free ≤ 0.25, hold in between; 2 of last 3 ticks |
| FR-5.5 | State shall be published within 10 s of the physical change; target p95 < 5 s | M | Measured with a stopwatch over 30 park/leave events |
| FR-5.6 | Accuracy shall be ≥ 95 % against manual ground truth in daylight | M | Confusion matrix over ≥ 500 slot-observations |
| FR-5.7 | Slots shall become UNKNOWN when the source node is unhealthy | M | Kill the node; within 30 s the dashboard shows UNKNOWN, not stale values |
| FR-5.8 | The node shall run within the latency budget on the chosen edge hardware without a dedicated accelerator | S | Documented benchmark on RPi 5 CPU |
| FR-5.9 | Night operation shall be supported with IR illumination and measured separately | S | Separate accuracy figure |

## 7. FR-6 — Slot monitoring, ultrasonic solution (the boxes, base system)

Each sensor sits in a box with an ESP32-CAM, one box per bay. The bridge on the server filters and votes for all boxes and speaks to the platform as the sonar nodes.

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-6.1 | Every bay shall have ultrasonic coverage | M | 1 box per bay with an overhead sensor (geometry justified in `04` §4.4): 60 for the lot, 10 for the pilot |
| FR-6.2 | Sensors that can hear each other shall not fire together | M | ≥ 60 ms between adjacent triggers of one node; the bridge gives neighbouring boxes different turns within the 2 s period (`04` §4.8); verified by logging simultaneous readings |
| FR-6.3 | Raw distance readings shall be filtered before a state decision | M | Median-of-3 + hysteresis on distance thresholds |
| FR-6.4 | The node shall publish per-slot state with `source = ultrasonic` and raw distance | M | Both `slot_events` and `sensor_readings` rows written |
| FR-6.5 | The node shall publish a heartbeat and register an MQTT LWT | M | Unplugging the node marks its slots UNKNOWN within 30 s |
| FR-6.6 | The solution shall not require the camera solution to function | M | Stop the zone node; ultrasonic states continue to update |
| FR-6.7 | Known false-negative modes shall be characterised, not hidden | M | Report includes the curved-surface echo-scatter case and the empty-slot-with-obstacle case |
| FR-6.8 | Every bay shall be measured within 2.0 s of its last measurement | S | Measured; a box takes 5 readings every 2 s, a node of 10 sensors 10 × 3 × 60 ms = 1.8 s; 2-of-3 confirmation completes within 30 s |

## 8. FR-7 — IoT platform

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-7.1 | The platform shall be fully self-hosted and start with a single `docker compose up` | M | Clean machine → running system in < 10 min |
| FR-7.2 | Device communication shall use MQTT with per-device credentials and topic ACLs | M | A gate node's credentials cannot publish to a slot topic |
| FR-7.3 | All slot events shall be persisted to a time-series store with a `source` discriminator | M | `slot_events` hypertable with `source ∈ {camera, ultrasonic, manual}` |
| FR-7.4 | The two monitoring sources shall never overwrite each other | M | Both sources present for the same slot and timestamp in the same table |
| FR-7.5 | A per-slot `primary_source` shall decide the displayed state | M | `ultrasonic`, the box, for a new slot; switchable at runtime from the dashboard |
| FR-7.6 | Node health shall be tracked via heartbeat + LWT | M | `nodes.last_seen` and online/offline state visible; a heartbeat the broker replays from its retained copy never brings a node online; a node's LWT always takes it offline and never moves `last_seen`; a retired node stays retired whatever it publishes |
| FR-7.7 | REST + WebSocket API shall serve the frontend; OpenAPI shall be published | M | `/docs` reachable; TS types generated from it |
| FR-7.8 | Payload schemas shall be defined once and shared by backend, edge nodes and frontend types | M | `shared/sp_schemas` imported by backend and edge; TS generated in CI |
| FR-7.9 | Retention: raw sensor readings 30 days, slot events 1 year, sessions indefinite | S | Timescale retention policies configured |
| FR-7.10 | Data shall be exportable as CSV and via a JSON API for the evaluation study | M | `/api/v1/export/slot_events?from=&to=&source=` |
| FR-7.11 | `platform/nodes.yaml` shall be the single source of the MQTT ACL, the MQTT users and the node table | M | `python -m scripts.gen_nodes --check` fails on a hand-edited ACL; a seed run retires every node the file does not list, unless a zone or an active slot still uses it |

## 9. FR-8 — Admin dashboard

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-8.1 | Live overview with KPI tiles: total / free / occupied / occupancy % / vehicles inside | M | Updates over WebSocket within 1 s of a state change |
| FR-8.2 | Live lot plan drawn from each slot's plan position in metres, with the roads, the one-way lane and the gates, colour-coded by state; the public board draws the same plan | M | Click a slot → its history and both sources |
| FR-8.3 | Entry/exit history table with plate crop thumbnail, type, colour, card UID, times, duration, fee, flags | M | Sortable, filterable, paginated, CSV export |
| FR-8.4 | Vehicle registry searchable by plate with per-vehicle visit history | M | Search returns in < 500 ms on 100 k rows |
| FR-8.5 | Zone/slot calibration editor: draw and edit polygons over a live frame, set each zone's vehicle class and each slot's plan position | M | Changes apply to the running node without redeploy; a zone with active slots keeps its class |
| FR-8.6 | Device page: node list, last heartbeat, state (online / offline / not seen yet / retired), firmware version, restart command; admins retire and restore nodes | M | A node that has never sent a heartbeat is shown as not seen yet, not offline; a node a zone or an active slot uses cannot be retired |
| FR-8.7 | Analytics: occupancy over time, peak-hour heatmap, average dwell time, entries/exits per hour, type and colour distribution | M | Backed by Timescale `time_bucket` / continuous aggregates |
| FR-8.8 | Review queue for `needs_review` plates and `mismatch_flag` sessions | M | Operator can correct and resolve; all corrections audited |
| FR-8.9 | Comparison page (see FR-10) | M | |
| FR-8.10 | Role-based access: admin / operator / viewer | M | A viewer cannot open a barrier |
| FR-8.11 | Audit log of every privileged action | M | |
| FR-8.12 | The admin dashboard and the login page shall offer a light and a dark theme | S | The first visit follows the system preference and a stored choice wins after that; no flash of the wrong theme on load; every admin page legible in both; the public board stays dark |

## 10. FR-9 — Public user view (LED board)

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-9.1 | A dedicated unauthenticated route shall render the availability board | M | `/board` loads with no login |
| FR-9.2 | The board shall show the free-slot count of each vehicle class as its dominant elements, readable from 15 m | M | Each class's free count ≥ 320 px digits at kiosk resolutions (1920×1080 and 1080×1920); contrast ratio ≥ 7:1 |
| FR-9.3 | The board shall show each vehicle class's free count beside a simplified, colour-coded lot plan | M | |
| FR-9.4 | The board shall show a FULL banner when free = 0 | M | |
| FR-9.5 | The board shall update over WebSocket with polling fallback | M | Kill the WS; board still updates within 15 s |
| FR-9.6 | The board shall display an "as of hh:mm:ss" freshness stamp and grey out after 30 s of staleness | M | |
| FR-9.7 | The board endpoints shall expose no plate, card, session, vehicle or node data | M | The availability and lot-plan responses carry only counts, slot states and geometry |
| FR-9.8 | The board shall be kiosk-safe: no scrollbars, no interactive chrome, auto-recover from reload | M | Runs 24 h unattended without intervention |
| FR-9.9 | A mobile-friendly variant of the same data shall exist for drivers | S | Same endpoint, responsive layout |

"320 px digits" in FR-9.2 means the count's computed font size, as the board has always been measured (doc `06` §8.1).

## 11. FR-10 — Evaluation and comparison

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-10.1 | A ground-truth logging mechanism shall exist | M | Operator marks true slot state from a tablet, or timestamped reference video is annotated |
| FR-10.2 | Accuracy, precision, recall, F1 and confusion matrix shall be computed per source | M | Over ≥ 1 000 slot-observations per source |
| FR-10.3 | Latency distribution (physical change → published state) shall be measured per source | M | Median and p95 |
| FR-10.4 | Cost shall be reported as CapEx per slot and per lot, plus install effort | M | Include cabling, mounting, compute amortised per slot |
| FR-10.5 | Scalability shall be reported as marginal cost and marginal effort of slot N+1, and of slot 100 | M | |
| FR-10.6 | Reliability shall be reported as availability %, MTBF proxy, and a catalogue of failure modes with observed frequency | M | |
| FR-10.7 | Disagreements between the two sources shall be logged and categorised | M | Every disagreement window stored with both readings and the ground truth |
| FR-10.8 | Results shall be reproducible from stored data | M | `eval/` scripts regenerate every figure from the database |

---

## 12. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Slot-state end-to-end latency | p95 < 5 s, max 10 s |
| NFR-2 | Gate ANPR latency (trigger → barrier command) | p95 < 1.5 s |
| NFR-3 | Dashboard live update latency | < 1 s from event ingestion |
| NFR-4 | Platform availability during a 72 h soak test | ≥ 99 % |
| NFR-5 | Data durability | No event loss on broker restart (QoS 1 + node-side buffer of 500 events), nor on a restart of the backend or the database, during which the broker keeps up to 1 000 messages for the backend. A card tap is a request, not an event: one made while the platform is away is not answered later, and the driver taps again |
| NFR-6 | Concurrent dashboard clients | ≥ 10 without degradation |
| NFR-7 | DB sizing | The lot's 60 bays × 2 sources at a 2 s tick could produce 5 184 000 rows/day if every tick were stored. Publishing on change plus a 60 s keep-alive (doc `06` §4.3) cuts it to about 237 000 `slot_events` rows a day for a simulated lot that runs day and night. Retention and compression must keep the DB under 20 GB/year: measured 9.9 GB, and 34.7 GB without the compression |
| NFR-8 | Security | No default passwords; MQTT ACL per device; JWT with refresh; public board endpoint read-only and data-minimised |
| NFR-9 | Privacy | Plate images retained 30 days by default; retention configurable; export/erase by plate supported. Uploaded photos (FR-3.11) follow the same retention while unlabelled or labelled unusable, and are kept once labelled usable, since they are the training data; they are stored without EXIF and served only to signed-in users. A gate camera's photo (FR-4.15) follows the same retention, and the photos of a vehicle that is still inside are kept until its session ends |
| NFR-10 | Maintainability | Every service starts from compose; a new slot is added by drawing a polygon, assigning a sensor index and placing it on the lot plan, and takes its zone's vehicle class, with no code change |
| NFR-11 | Portability | Edge node code runs on both x86 and ARM64; models exported to ONNX |
| NFR-12 | Observability | Structured JSON logs, health endpoints, per-node metrics |

---

## 13. Constraints

| ID | Constraint |
|---|---|
| CON-1 | Vietnamese plate formats per the current registration regulation (TT 24/2023/TT-BCA): 1-line long plate and 2-line square plate; white/yellow/blue/red backgrounds by vehicle category |
| CON-2 | Self-hosted only — no mandatory cloud dependency; the system must run fully offline on a LAN |
| CON-3 | Free/open-source or academically-licensed components only; check the licence of every pretrained weight before use |
| CON-4 | Ultrasonic solution restricted to a covered/overhead-mountable area (see `04` §5.4) |
| CON-5 | Student budget; hardware BOM in `07` must stay within the chosen tier |
| CON-6 | No vehicles in the BOM |
| CON-7 | Both monitoring solutions must be installable on the same bays simultaneously — the pilot finger's ten, boxes and zone camera — since the comparison depends on it |

---

## 14. Definition of done for the whole project

1. `docker compose up` on a clean machine brings up the full platform.
2. A real vehicle drives to the entry gate; within 1.5 s the plate, type and colour appear on the dashboard; the card taps; the barrier opens.
3. The vehicle parks in a bay; within 5 s both the LED board and the dashboard show one fewer free bay of its class, from *both* sources independently.
4. The vehicle leaves; the card is returned; the session closes with a duration and fee; the plate matched.
5. A node is unplugged; its slots go UNKNOWN within 30 s and the board degrades honestly instead of lying.
6. `eval/` regenerates the full comparison — accuracy, latency, cost, scalability, reliability — from stored data, with confusion matrices for both sources.
7. A motorbike parks in a pilot bay and both sources report it within 30 s.
8. The board shows the motorbike and car free counts separately.
9. A registered tag's session whose exit plate fails FR-4.5's comparison is held at the exit barrier.
10. `/admin` draws all 60 bays of the lot on the lot plan.

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-09-17 | 2a (`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §12) | FR-9.2 | The board shows two free counts, one per vehicle class, beside the lot plan. The criterion was "count occupies ≥ 30 % of viewport height" and became "each class's free count ≥ 320 px digits at kiosk resolutions": two counts cannot each take 30 % of a portrait screen and leave room for the plan. |
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §3) | Intro, FR-1.7–1.9, FR-2.3, FR-2.4, FR-2.6, FR-2.7, FR-3.1, FR-3.3, §4.1, FR-4.5, FR-4.8, FR-4.9, FR-5.1, FR-6.1, FR-6.8, FR-7.6, FR-7.11, FR-8.2, FR-8.5, FR-8.6, FR-9.3, FR-9.7, NFR-7, NFR-10, CON-7, §14 | Motorbikes moved into scope on 2026-09-09 (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`): a 60-bay lot of 50 motorbike and 10 car bays, four lanes, and a ten-bay motorbike pilot. Plans 1 to 2c-4 built it: lanes by class, registered tags, per-class fees, the lot plan, and the node lifecycle. Seven requirements are new; none is renumbered. |
| 2026-11-29 | 4e (`docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §11) | §1, FR-3.11–3.13, FR-4.5, FR-4.10–4.13, FR-8.12, NFR-9 | Plan 4 (plans 4a to 4d) added recognition from uploaded photos with a measured confidence, sending an upload to a gate as its camera, and the exit decision: an unreadable or differing plate holds the barrier until someone releases it, an outage opens it, and a vehicle that looks different is flagged. FR-4.5 is rewritten for that decision and reverses part of B4, as the note under §5 explains; NFR-9 covers the uploaded photos. Eight requirements are new; none is renumbered. |
| 2026-12-24 | 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`) | §1, FR-1.5, FR-1.7, FR-3.7, FR-3.13, FR-4.5, FR-4.11, FR-4.13, FR-4.14–4.18, NFR-9 | Plan 5 (plans 5a to 5c) guards the gates against wrong plates. A clearly different vehicle is now held: this replaces ruling P4 of plan 4, under which the appearance never held a barrier. A plate that is already inside holds both vehicles, a gate's camera can send its photo to the platform, a plate must be on a vehicle, and the operators' answers are counted. The outage rule (R9 of plan 4) now has two exceptions, as the note under §5 explains: a vehicle on a plate that is already inside, and, by the user's decision of 2026-12-24, a card without a capture while another vehicle is held there and unanswered. Five requirements are new; none is renumbered. |
| 2026-12-24 | After 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md` §17) | FR-4.15 | A card tapped more than 120 s after the exit photo is judged on it instead of opening the barrier as an outage. The user chose the rule. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | FR-6.3, FR-6.8, NFR-5, NFR-7 | Three readings a sonar sensor instead of five, a sweep within 2 s. NFR-5 now covers a restart of the backend and of the database, and says that a card tap is not kept. NFR-7's 3.4 GB came from one day on which the simulated lot had run for a few hours only; the measured size replaces it. |
| 2026-12-27 | Box first (`docs/superpowers/specs/2026-12-27-box-first-design.md`) | §6, §7, FR-6.1, FR-6.2, FR-6.8, FR-7.5, CON-7 | A box over every bay is the base system and the zone cameras are an optional upgrade. Neighbouring boxes need turns, because no common node keeps them apart any more. No requirement was added or removed. |
