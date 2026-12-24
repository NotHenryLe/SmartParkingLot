# Plan 5b follow-ups: the gate's photo

This file lists what plan 5b delivered, what its acceptance on a throwaway stack found, what must be settled before a real
camera is switched on, what is open, and what plan 5c builds on. The design is
`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`; the plan is
`docs/superpowers/plans/2026-12-23-gate-anti-spoofing-5b-gate-photo.md`.

## 1. What plan 5b delivered

- **A gate can send its photo.** `POST /api/internal/gates/{gate_id}/captures`, one token per gate, made from
  `GATE_CAPTURE_SECRET`. The recognizer reads the photo, the platform chooses the vehicle and the plate of that gate's lane, and
  the entry or exit is judged on them. The same photo sent twice is one capture.
- **Two new reasons a plate does not count:** it is not on a vehicle (`plate_not_on_vehicle`, a plate held in the hand), or there
  is more than one valid plate in the zone (`several_plates`).
- **The card may come before the photo.** A tap at an exit waits up to 5 s for its photo, outside the MQTT handler. A dead camera
  or recognizer makes one vehicle wait; then an outage alert is open and the next ones pass at once, flagged.
- **A leftover photo opens nothing.** A second photo of the vehicle that is driving off can make the next one wait, but the
  barrier does not open for it (design, section 15).
- **The staff see the gate's photo:** in the held panel, the review queue and Recognition, where gate photos and uploads are
  listed, counted and exported apart. The entry photo of a vehicle that is still inside is kept past 30 days.
- **A switch for each gate:** `python -m scripts.gate_camera on|off|token <gate>`, with an optional zone. All gates are off.
  Migration `0009` only adds.

## 2. Acceptance (2026-12-24)

Project `spl-5b`, ports 15432, 11883, 18000 and 13000, its own generated secrets, the recognizer image and the model files of the
live stack mounted read-only. Removed afterwards. The results below are those of the final code (`5fb25d2`), except the
browser, which was checked before the last fixes; of these only two texts show there, and one of them was looked at again.

**Gates:** on the final code lint, schemas (150 tests), backend (1009), recognizer (82), contract, frontend (141), build, db (426) and
unity (111) pass. The ml gate was skipped: this worktree has no `ml/.venv`, and 5b does not touch `ml/`.

**The rule of the exit** was compared with the one before the last fix over 586 orders of up to three photos around one card, in four
runs: for one vehicle, nothing that was held opens now.

**Photos as a gate.** A small client sent the photo over HTTP and the card over MQTT. Cars from VTID2, most with a synthetic plate
pasted on:

| Scenario | Session | Result |
|---|---|---|
| One photo in and out | 283 | left, `match` 1.00 |
| White sedan in, its plate typed to that of a black SUV, the SUV out | 284 | held, `appearance_mismatch`, similarity 0.68 |
| A bare plate at the exit | 285 | held, `plate_unreadable`, "Plate not on a vehicle" |
| A photo of two vehicles, each with a plate | 286 | held, `plate_unreadable`, "More than one plate" |
| The card 0.2 s after the upload began | 287 | waited, judged on the photo, open 0.94 s after the upload began |
| Two cards without a photo | 292, 293 | the first opened after 5.1 s with one outage alert, the second after 0.07 s; both flagged |
| One photo sent twice at once | 288 | one session, the same answer twice |
| The recognizer stopped | 295 | the photo ended after 5.0 s, the barrier opened 5.1 s after the card; flagged, and the photo is in the history as `not analysed` |
| A photo that failed and belongs to nobody, then the next vehicle's card before its photo | 289 | waited 1.6 s for its own photo, `match`, no alert |
| Another car with the right plate, its second photo fails | 290 | held, `appearance_mismatch` |
| The right car, its second photo fails | 291 | left after 0.08 s, `match`, no alert |

**Time,** from the start of the upload to the barrier command, with the tap 0.2 s after the upload began, one vehicle after
another, 1920 × 1080:

| | Vehicles | Median | p95 | Longest |
|---|---:|---:|---:|---:|
| Entry | 50 | 0.77 s | 1.26 s | 1.44 s |
| Exit, the ones that opened | 26 | 0.89 s | 1.24 s | 1.28 s |
| of this, the recognizer | 100 photos | 0.73 s | 1.18 s | 1.37 s |
| Four gates at once, ten rounds, the photo's answer | 40 photos | 2.09 s | 3.77 s | 4.07 s |

NFR-2's 1.5 s is met one vehicle at a time, and no photo of the 140 missed the 5 s limit. The other 24 exits were held;
the first eight were looked at, all `plate_unreadable`: no plate found, a plate that was not on a vehicle, or one read with too
little certainty. The frames are photos shrunk into a larger picture, with a synthetic plate pasted on. They measure the time,
not the reading.

**The mock for 10 minutes with every gate switched off:** 62 vehicles in and 21 out, no error in the backend, the mock or the
recognizer, no tap that waited.

**In the browser,** both themes: the held panel with the two new reasons, the review queue with whole photos, the history with
`Gate cameras`, the result of a gate photo (the vehicle and plate that were judged have a thick frame; a photo without a vehicle; one
that was not analysed), Evaluate with both choices, and the new settings checkbox. No error in the console.

Found on the stack and fixed: a failed photo that belonged to nobody let the next vehicle out at once as an outage, without
waiting for its own photo. The text "No vehicle was found in one of the photos" stood beside photos in which a car is plainly
seen.

## 3. What was not run

- **A real gate camera.** The photos came from a script on the same PC, so the time a camera needs to take and send one is not in
  the figures.
- **Real gate photos.** VTID2 is roadside photos. How often the plate on a vehicle is not found at a real gate is unknown, and every
  such exit is held for a guard. Measure it at the first gate before the exits rely on it.
- **Motorbike photos** with two shots of the same motorbike: still none, so the motorbike hold stays off.
- **Unity against a running platform.** Its EditMode tests ran.

## 4. Before the first real camera

1. **At an entry: one photo per vehicle, or a change in the platform.** A second photo of car 1 leaves a pending session with car 1's
   plate, and car 2, tapping before its own photo, gets it. At the exit both are held: car 1 for the duplicate plate, car 2 for the
   plate mismatch. Nothing opens wrongly, but both drivers are honest. Either the camera sends one `event_id` per vehicle, or an
   entry waits for its photo as an exit does, or a pending session whose plate is already inside is not used.
2. **The clocks.** Tap times come from the node, photo times from the platform. A node more than 30 s slow never finds its photo; a
   difference of a second or two decides whether a failed photo counts as before or after the tap. NTP on every gate node belongs in
   its installation guide.
3. **Both gates of a lane on.** With a photo at one side only the vehicles are not compared.
4. **The zone.** Set `--zone` when the neighbouring lane is in the picture. Giving `on` without `--zone` removes a saved one, and
   says so.
5. **The secret stays.** Nothing warns when `GATE_CAPTURE_SECRET` is removed while a gate is on; that gate then records nothing.
6. **Two plates on one car.** The plate detector missed the second plate on the same car at 4 of 4 places tried, and it read the
   maker's badge as a plate once. `several_plates` works for two vehicles, not reliably for two plates on one.
7. **A tap at an entry does not wait** for its photo: it opens without a plate, and the vehicle is held at the exit. The camera
   must fire before the card reader is reached.

8. **A held vehicle and a second card.** Found by the last review, reproduced, and the same rule is on `main`. A vehicle is held and
   its photo now belongs to its session. Its driver taps another card that is inside. That tap finds no photo of its own, so it
   counts as a dead camera (R9) and the barrier opens, flagged and with an outage alert. It needs a second card with an open
   session. A cure: while a vehicle is held at a gate, a tap there without a photo does not open as an outage. The price: when the
   camera really is dead, the vehicles behind a held one wait for the guard who is already on the way. This changes a decision (R9),
   so it needs the user's word. It is the first point for plan 5c.

## 5. Rollout and rollback

- **Rollout.** Migration `0009` runs in the backend's entrypoint. Rebuild the backend, the frontend and the mock together. Set
  `GATE_CAPTURE_SECRET` in `.env` (32 characters or more). Nothing changes until a gate is switched on.
- **Check before a gate is switched on:** the gate has a direction and a vehicle class (`accepts`), and no simulator drives it: the
  photo route refuses a gate for 5 minutes after a simulator's last event there. The vehicles already inside entered without a photo, so their exits are not compared. An upload sent to an entry before `0009` counts
  with its first vehicle: look for open sessions whose entry detection has a `recognition_id`.
- **Rollback.** Switch the gates off, release every held vehicle, then `alembic downgrade 0008` (ask first), then the old images. The
  downgrade turns gate photos into uploads for good.

## 6. For plan 5c (docs and measuring)

- Documents `01` to `08` do not know the gate photo yet. Doc `02`: FR-3.13 and NFR-9 (the 30 days: an entry photo of a parked vehicle
  outlives them), FR-4.11. Doc `06`: the photo route, `origin` in the query parameters of lines 417 and 422, the two plate issues,
  the new setting. `platform/README.md`: the switch and the secret. The points 5a left for 5c stay too.
- Measure at a real gate: how often the photo is read, both limits of the similarity, the time from the camera.

## 7. Small points left open

**Exit**
- A capture with another plate, or an unreadable one, followed by one that was not analysed, all before the tap, opens as a flagged
  outage, as it does on `main`: nothing says whether it was the vehicle before. This holds also when a still older capture showed the
  expected plate.
- When a vehicle leaves on an analysed photo that was followed by a failed one, the first photo now belongs to it. If the next
  vehicle's own photo fails too, that one leaves as a flagged outage. Before the last fix it could be held, by accident, on the photo
  of the vehicle before.
- A driver who is already held and taps while a photo of that gate is being read is set aside until it is done. If the guard
  releases the vehicle in that moment, the tap raises an unknown-card alert for a vehicle that has just left.
- A vehicle with no plate to expect (unreadable at the entry, no tag) and a failed photo is held if a photo that can be read comes
  during its wait. Before, it left as an outage.
- A leftover photo that shows the very plate the next card expects (swapped cards, a copied plate) is judged at once.
- A vehicle whose entry plate was unreadable, tapping early with a leftover there, is held at once, and the guard sees the photo of the
  vehicle before.
- While an outage alert is open, nothing waits; the next photo that is analysed closes the alert.
- The outage alert says "no capture to check" also when there is a photo that was not analysed.
- A tap handled while the broker is away, or while the backend stops, closes its session and the barrier command is lost. This is
  older than 5b, but the window is up to 20 s longer.

**Uploads sent to a gate**
- One upload sent to two gates keeps only the last choice of vehicle, so a comparison can use the wrong one, or hold wrongly.
- A card tapped through "Send to gate" is judged without the lot-wide lock.
- The compare page offers uploads only.

**Data**
- `vehicles.visit_count` can miss a visit when two photos of one known vehicle are judged at once.
- After a cancellation between the two commits, `sent_session_id` of a photo stays empty.
- After more than 30 days parked, the entry photo goes at the first clean-up after the exit, maybe before a warned case is
  answered. A session that is never closed keeps its photo for ever.

**Dashboard**
- The Level filter loads every photo of the chosen origin with its vectors. Leave the vectors out before there are many.
- With several plates that are not on a vehicle, the held card shows the main one only.
- The filter boxes of the history stand one below the other, four now. The layout is older than 5b.
- The comment in `main_subjects` (`recognition_rules.py`) still says "the largest first"; the recognizer sorts by area times score.

## 8. Decisions taken while building

The plan and the design left these open. Each with what it costs if it is wrong.

1. A photo's `event_id` used at another gate is answered 409; the same photo sent again is answered before it is decoded. Cost: none
   known.
2. A plate read of more than 16 characters reaches the exit as "no text", its issues kept. Cost: the guard sees no text for it.
3. An upload sent to two gates keeps the last choice of vehicle. Cost: such a demo compares the wrong vehicle.
4. Taps are judged one at a time for the whole lot. Cost: some milliseconds.
5. A second tap of a card that already waits is dropped. Cost: a tap lost in a window of milliseconds.
6. Every tap that was set aside gets one log line, `tap waited`. Cost: one line.
7. The 5 s start when the tap's turn comes, 20 s in all. Cost: a tap waits up to 5 s more.
8. A leftover photo is never linked to the vehicle before. A tap whose newest photo does not show the expected plate waits for a newer
   one. (Two earlier rules that did link it opened a barrier wrongly in tests and were withdrawn.) Cost: a vehicle that will be held is
   held up to 5 s later.
9. A failed photo that came after the tap is used only when there is no other. Cost: with a leftover photo there, it holds the vehicle.
10. With no photo there, every tap waits. Cost: an unknown card is refused up to 5 s later.
11. The page of a gate photo keeps the general judgement of each reading; one line and thick frames say what the gate judged. Cost: the
    level of a second plate shows only in the list.
12. A tap whose newest photo was not analysed waits too. Cost: the first vehicle at a stopped recognizer waits 5 s more.
13. A failed photo does not hide the analysed one just before it, if that one shows the expected plate. Cost: section 7, "Exit", the
    first point.
14. A second photo at an entry (section 4, point 1) and a held vehicle with a second card (section 4, point 8) were not fixed in 5b.
    Cost: none until a camera is on; then those two cases.
15. Documents `01` to `08` are amended in 5c. Cost: they lag behind the code until then.
