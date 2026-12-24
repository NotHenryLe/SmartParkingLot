# Plan 5c follow-ups: the second card, the photo that is left over, and the measuring

This file lists what plan 5c delivered, what its acceptance on a throwaway stack found, what the user must collect, what must
be settled before a real camera is switched on, how 5b and 5c go live together, and what is open. The design is
`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md` (section 16 for 5c); the plan is
`docs/superpowers/plans/2026-12-24-gate-anti-spoofing-5c-measuring.md`.

## 1. What plan 5c delivered

- **A second card does not open for a held vehicle.** While a vehicle is held at an exit and no guard has answered for it, a tap
  there without a photo is refused, and the guard gets a `card_while_held` alert that names both sessions. This closes point 8 of
  5b's follow-ups and changes R9; the user chose it on 2026-12-24.
- **A second photo of one vehicle no longer gives its plate to the next one.** A second photo of the vehicle that just went in makes no
  session, and the photos that waited with it are retired when its card opens a session. This closes point 1 of 5b's follow-ups.
  One case is left: a vehicle that was photographed and turned away (section 6).
- **A failed second photo does not hide the good one before it** at an entry, as at an exit since 5b.
- **An entry waits for its photo,** up to 5 s, as an exit does. A dead entry camera costs one vehicle that wait; then an
  `entry_camera_outage` alert is open and the next ones go in at once. This closes point 7; the user chose it on 2026-12-24.
- **The backend warns at its start** when a gate is on and `GATE_CAPTURE_SECRET` is not set (point 5).
- **A tool that measures the vehicle check** on pairs of photos with the platform's own rules, and a first report on public photos
  of cars. `ml/README.md` says how to take the photos and how to run it.
- **The documents** 01, 02, 03, 06 and 08 and the READMEs describe plans 5a to 5c. FR-4.14 to FR-4.18 are new.
- No migration.

## 2. Acceptance (2026-12-24)

Project `spl-5c`, ports 15432, 11883, 18000 and 13000, its own generated secrets, the recognizer image and the model files of the
live stack mounted read-only. Removed afterwards. The new rules ran on the final code (`afab31b`); 5b's scenarios and the times on
`c219819`, which differs only in the plate that staff type on a failed photo; the simulator and the browser on `7f5e082`; the rollback on `6b90108`.

**Gates:** lint, schemas-tests, backend-tests, recognizer-tests, contract, frontend and build pass on `35df4f6`; db (499 tests) and the ml tests (193
passed, 5 skipped) on `afab31b`, after which one sentence of doc 03 changed; unity (111 of 111) on `8bf95cc`, after which nothing changed in the
simulator, the packages or the frontend. A merge must run all ten again on the merged result.

**The new rules,** with a script that sends photos over HTTP and cards over MQTT:

| Scenario | Result |
|---|---|
| A black SUV leaves on the card of a white sedan whose plate was typed to match | held, `appearance_mismatch`, similarity 0.68 |
| A second card there, without a photo | refused after 5.2 s, the barrier stays closed, `card_while_held` names both sessions; the second card's own session is untouched |
| The guard answers "Wrong vehicle", the second card again | opens after 5.1 s as a camera outage, flagged |
| The same with a release instead of the answer | the same |
| Three photos of one vehicle, two before its tap and one after; the next driver taps 1 s before the photo | each session has its own plate; the third photo makes no session |
| A tap at the entry 1 s before the photo | opens with the plate, about 1 s after the upload began |
| Two taps at the entry without a photo | the first opens after 5.1 s with one `entry_camera_outage`, the second after 0.06 s; the next photo ends the alert |
| The driver taps again while the barrier opens | refused after 0.1 s; the vehicle behind waits for its own photo only |
| A vehicle is photographed and turns away; three drivers behind it tap 0.2 s before their photo | the first gets the plate of the vehicle that left, the second and third get their own |
| A good photo, then one that is not analysed, then the tap | opens at once with the plate of the good one, no outage alert |
| Another vehicle leaves its photo, the next one's fails, staff type its plate, the driver taps | goes in on the typed plate |

5b's eleven scenarios gave the same results as in 5b.

**In the browser,** both themes: both new alerts on the live overview, the refusal in the Activity list, no error in the console.

**Time,** from the start of the upload to the barrier command, one vehicle after another, 1920 × 1080:

| | Vehicles | Median | p95 | 5b: median / p95 |
|---|---:|---:|---:|---|
| Entry, the tap 0.2 s after the upload began | 25 | 0.82 s | 1.38 s | 0.77 / 1.26 s |
| Exit, the ones that opened, the same tap | 13 | 1.04 s | 1.40 s | 0.89 / 1.24 s |
| Entry, the tap 0.5 s before the upload | 25 | 0.81 s | 1.31 s | went in without a photo |

NFR-2's 1.5 s is met on an idle PC. With another program on 6 of its 16 cores the last row was 1.87 s and 2.64 s: the PC of a real gate needs
its processor for itself.

**The simulator for 10 minutes with every gate switched off**: 48 vehicles in and 11 out, no error and no warning in the
backend's log, no tap that waited, no `card_while_held`.

**The rollback** of `platform/README.md`: walked through in the order that is written there. The gates were switched off, nothing was held, the backend was stopped, 6 alerts of
the new types were deleted, and `alembic downgrade` went 0009, 0008, 0007, 0006 without an error. The backend image of the live system (5a)
then started on that database and answered for alerts and sessions; the new one upgraded it to 0009 again.

**Found on the stack and fixed:** a driver who tapped before the photo waited the whole 5 s, although the photo had come, whenever this
plate or the one of the vehicle before was not read (median 4.6 s from the upload, now 0.8 s). A photo that began after the
tap now ends the wait.

**Found and left, because the user approved the rule:** when the photo was there before the tap, the vehicle before went in at most 30 s ago
and one of the two plates was not read, the tap waits 5 s for a newer photo, because nobody can tell whose photo it is. With these
pasted plates, of which half are unreadable, that was 19 of 25 vehicles close behind one another. At a gate that reads nine
plates of ten it would be about one in five of the vehicles that follow within 30 s. See section 4, point 2.

**Found by the final review and fixed:** a leftover photo could hand the wrong plate on from driver to driver down a queue; a failed second photo
threw away the good one before it; the measuring tool's list could pair a photo with its own copy, which would count as a
vehicle that was never held.

## 3. What the user must collect

- **130 motorbikes, two photos each** (the rear, at least an hour apart or in other light, the plate readable, half of them with a
  rider), then 130 cars. `ml/README.md` has the folders and the two commands. Until then the motorbike hold stays off, and how often
  an honest driver would be held is unknown.
- **What the first report says and what it does not:** (measured again after the colour fix: 35.4 % held, 45.0 % warned, 18.0 % passed,
  1.5 % not compared, `ml/reports/2026-12-24-gate-pairs-vtid2-new-colours.md`) two different cars are held in 37.3 % of 16,770 pairs, warned in 47.8 %, passed in 13.4 %,
  not compared in 1.5 %. These are roadside photos of cars, not gate photos. They say nothing about honest drivers and nothing about
  motorbikes.

## 4. Before the first real camera

From 5b's list, points 1, 5, 7 and 8 are closed. Left:

1. **Closed on 2026-12-24, after this file was written:** the user chose the cure below, without the condition that the last vehicle has left (design, section 17).
   **A tap more than 120 s after the exit photo opens the barrier. This needs the user's decision before the first exit camera.** The photo is then
   too old to be found, the tap counts as a camera outage (R9), and the barrier opens, although the wrong plate was read.
   A thief can wait two minutes at the arm; an honest driver who looks for his card that long raises a false outage alert.
   Older than 5c, found and reproduced by its final review. A cure: when the gate's newest photo came after the last vehicle
   left and belongs to nobody, judge the tap on it, however old it is. The price: a vehicle that was photographed and
   backed out leaves a photo on which the next one is judged, and held, if its own photo does not come.
2. **How many photos the camera sends for one vehicle.** The best is one per vehicle. If the 5 s wait of section 2 is felt at the gate,
   there are three ways to shorten it, to choose from real photos: a shorter window than 30 s when a plate was not read, 2 s
   instead of 5 s, or the likeness of the two vehicles instead of their plates.
3. **The clocks.** Tap times come from the node, photo times from the platform. Since 5c a second or two matters at an entry
   too, and with a node more than about 5 s slow a driver can get the plate of a vehicle before. NTP on every gate node.
4. **Both gates of a lane on.** With a photo at one side only the vehicles are not compared.
5. **The zone.** Set `--zone` when the neighbouring lane is in the picture.
6. **Two plates on one car.** `several_plates` works for two vehicles, not reliably for two plates on one.
7. **The session's name in the tap.** A node may name the session that its photo got. The platform then takes that one, also when that photo
   was not analysed and a good one waits before it. A node that takes several photos should name none, or the first good one.
8. **The plate that is not found on its vehicle.** How often this happens at a real gate is unknown, and every such exit is held.

## 5. Rollout of 5b and 5c together, and rollback

With them go the two changes made after this file was written: the late tap (section 4, point 1) and the colour (section 6).

**Live since 2026-12-24 16:08Z,** at the user's word, with main at 6d454eb and the database at `0009`; about 20 s without the backend. No real vehicle was
held. Backup: `D:/spl-backups/spl-0008-before-5bc-2026-12-24.dump`. The images from before are kept as
`smartparkinglot-{backend,frontend,mock,recognizer}:before-5bc`. Every gate's camera is off and `GATE_CAPTURE_SECRET` is not set.

- **Before.** A backup. Look for vehicles that are held now: every real session that is open, has an `exit_hold_reason` and no answer.
  With 5c each of them refuses taps without a photo at its gate:
  `SELECT id, exit_gate, exit_hold_reason FROM sessions WHERE status = 'open' AND exit_hold_reason IS NOT NULL AND exit_verdict IS NULL AND NOT sim;`
  Release or force-close those whose vehicle is gone.
- **Rollout.** Rebuild the backend, the frontend, the mock and the recognizer together; the mock mounts the simulator's code of the checkout.
  Without the recognizer the colour fix does not go live, and nothing says so. Tag the four images that run now first, for the rollback.
  Migration `0009` runs when the backend starts; 5c, the late tap and the colour have none. `GATE_CAPTURE_SECRET` stays empty until there is
  a camera. Every gate is off, so entries and exits work as before, with one exception: the second card.
- **Rehearsed on 2026-12-24** with main at 76a47c5, on a copy of the backup of 2026-12-23 (63,677 sessions, 120,034 detections) and all four images
  new: `0008` and `0009` ran and every service was healthy within 12 s; the mock's vehicles went in and were linked to their bays; all 39 plain API reads
  answered; on 107 labelled cars seen from the front or the rear the recognizer's wrong blue went from 39 to 2. With two gate cameras on, another car's
  card 125 s after the exit photo was held, and the right card on a photo 3 h old opened at once, without an alert.
- **Rollback.** `platform/README.md`, "Rollback of plan 5". Older code cannot load the alerts `card_while_held` and `entry_camera_outage`, so they are
  deleted first.

## 6. Small points left open

**Found while building, older than 5c**
- **Closed on 2026-12-24, after this file was written** (`ml/reports/2026-12-24-colour-roi.md`; the cause was the one below).
  **The colour.** The recognizer read 104 of 257 cars as blue; of the 24 looked at, one or two are blue. The likely cause, not traced: for a
  front or rear view the colour is read from a band of the box that is mostly window glass (`spl_recognizer/colour.py`). The white
  sedan of section 2 is one of them. It weakens the colour half of the vehicle check. Worth a task of its own.
- `POSTGRES_PORT` in `.env` is the port on the host and, through `env_file`, the backend's too: with any value but 5432 the backend
  waits for the database for ever.
- `_create_pending` updates `detections` by `event_id` without the time, so it looks through every chunk of the table.
- **Closed on 2026-12-24 in c31449b. Found in the rehearsal that day, older than plan 5: a CSV export stopped the whole backend.** `api/v1/export.py` formatted every row without a pause:
  21 s for `slot_events.csv`, 4.5 s for `sensor_readings.csv`, 1 s for `sessions.csv`. No card was answered meanwhile, and the nodes were marked offline.
- **Closed on 2026-12-24 in b30b67b, the same: the session lists took about 3 s while the week's chunk of `detections` was almost empty,** on Thursdays from
  00:00 UTC. The planner then read the table by time and not by session. An exit tap could too, for a vehicle that went in without a photo.

**At the gates**
- A held session has no age limit: one that is forgotten refuses taps without a photo until somebody answers or closes it.
- The first driver behind a vehicle that was photographed and turned away gets that one's plate when he taps before his own photo, or
  when his own photo was not analysed. He is held at the exit. Nothing tells the staff at the entry.
- A camera that sends the photo of the vehicle before again, after the next driver's tap, does the same.
- A second photo without a readable plate, taken before the tap, hides the good one before it.
- A vehicle photographed less than 5 s after the last one's tap waits up to 5 s. If a second photo of it fails meanwhile, it goes in without a plate.
- A driver who taps 55 to 60 s after his photo, behind a vehicle whose plate was not read, can lose the photo to the clean-up while he waits.
- A vehicle that drove off after its photo raises no "abandoned" alert when the next one goes in within 60 s.
- A tap that names a session whose photo was not analysed gets that one, also when staff or a good photo know better (section 4, point 7).
- An upload that waits alone at a gate is still taken by a real tap, as plan 4d made it, and that session stays marked as simulated.
- 5b's section 7 is otherwise unchanged.

## 7. Decisions taken while building

The plan and the design left these open. Each with what it costs if it is wrong.

1. An answer counts only when it was given after the hold began. Cost: after "Wrong vehicle" was marked while the vehicle was parked, the
   guard must answer once more at the exit.
2. A hold has no age limit in the new rule. Cost: see section 6.
3. Only sessions that are real or simulated as the tap is count, for the refusal, the leftover photos and the vehicle before. Cost: a
   leftover of the other kind stays for its 60 s.
4. A real tap takes a real photo before a newer upload. Cost: none known.
5. A tap at a full lot does not wait. Cost: none; it is refused whatever the photo shows.
6. One entry photo that was not analysed does not make the tap wait for a newer one. Cost: that vehicle goes in without a plate.
7. No `entry_camera_outage` while the newest photo proves that the camera works. Cost: a camera that dies right after it is reported one or
   two vehicles later.
8. A photo that began after the tap is of the vehicle that tapped. Cost: section 6, the photo that is sent again.
9. For a list that is no gate set, the report chooses no threshold and says that its same-car pairs prove nothing. Cost: one sentence.
10. Pairs that were not compared do not count towards the 130, and the plate check is judged by vehicles, not by photos. Cost: a few more
    vehicles to photograph.
11. The answer "may hold" is for the shipped `appearance_low` only; a newly chosen value needs its own, on the second half. Cost: about 260
    vehicles to prove a new value.
12. A photo that began within 5 s after the last vehicle's tap may be of that vehicle, whatever plate it shows. Cost: section 6, the vehicle that comes so soon.
13. At an entry a photo that was not analysed gives way to the good one before it, when that one is certainly not of the vehicle before. Cost: section 6, the
    vehicle that turned away.
14. The 120 s of section 4 were not changed, because it is a rule of the exit. Cost: that way out stays open until it is decided. (Decided the same day: section 4, point 1.)
15. In the user's own folders a photo at most 4 bits from the entry photo is a copy. Cost: two photos taken in one burst count as one.
16. A plate that staff typed before the tap makes a failed photo a good one. Cost: none known.
17. Doc 03 and the spec keep Appendix A's older figures as the dated measurement they are, beside today's.
