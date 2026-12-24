# Plan 5: catching wrong plates at the gates (design)

**Date:** 2026-12-23
**Series:** plan 5, after plan 4 (vehicle recognition, 4a to 4e, merged 2026-11-29 as `4601864`).
**Builds on:** `2026-11-24-vehicle-recognition-4-design.md` (called "spec 4" here), above all its
§6.5 to §6.9; doc `02` FR-1.5, FR-4.5, FR-4.11 and FR-4.13; doc `08` §7.
**Changes:** ruling P4 of spec 4 ("the appearance never holds a barrier"). See §5.4.
**Status:** approved by the user on 2026-12-23. A second reader checked it against the code before the approval, and
the corrections are in. Plans 5a (`0285482`) and 5b (`f0519be`) are built and merged; 5c is built. §14 was added after the
approval, while planning 5a, §15 and Appendix C while planning 5b, §16, with a change of R9 by the user, while planning 5c, and §17,
also the user's choice, after it.

---

## 1. Intent

The user asked for anti-spoofing "to avoid deliberately or accidentally wrong plates". Today the exit
compares two plate texts. If the text matches, the barrier opens, whatever vehicle carries the plate.

The theft this leaves open is the simple one: ride in on an old motorbike, move its plate onto a
better one inside, and ride out on the same card. Card and plate both match.

This plan makes the platform look at the vehicle as well as the text, notice a plate that is already
inside, and insist that a plate is on a vehicle. A person still makes every decision to let a doubtful
vehicle out.

### 1.1 Decisions

"User" rows are the user's. "Proposed" rows are Claude's and are open to correction at approval.

| # | Source | Decision |
|---|---|---|
| U1 | User | The aim is wrong plates, deliberate or accidental |
| U2 | User | This belongs at the gates, not in the ceiling box, whose camera only reports occupancy |
| U3 | User | When the plate matches but the vehicle is clearly different, the exit barrier **stays closed until the guard decides**. When the system is only unsure, it warns and the barrier opens |
| U4 | User | Approach B of §4: the gate's photo goes through the recognizer the platform already has |
| P1 | Proposed | A plate that is already inside: the entry barrier opens, the guard is told at once, and **both** vehicles are held at the exit until the guard has settled it (§5.5) |
| P2 | Proposed | A plate that is not on a vehicle of the lane's class counts as unreadable (§5.2) |
| P3 | Proposed | More than one plate in the gate's zone counts as unreadable (§5.2) |
| P4 | Proposed | Motorbikes: a low image similarity only **warns** until it has been measured on motorbike photos; then an admin turns the hold on (§5.3, §7) |
| P5 | Proposed | Every held vehicle ends with the guard's answer, right vehicle or wrong vehicle, so the false-alarm rate is a query (§5.6) |
| P6 | Proposed | A card tap waits for the photo that is being analysed, so a quick tap cannot skip the check (§5.1) |
| P7 | Proposed | The mock and Unity each gain two scenarios, a swapped vehicle and a copied plate, without adding holds overall (§5.7) |
| P8 | Proposed | Printed and on-screen plates wait for a real gate camera and a lamp test (§8) |

### 1.2 What the code does today

Checked in the code at `03e4603`. Only the pure function `exit_decision` was run; there was no
end-to-end run.

- **Gate cameras get no appearance check.** `ingestor._on_gate_event` calls `on_gate_event` without a
  `recognition_id`; only `send_to_gate` passes one. `_appearance` then answers `unknown`, and
  `exit_decision` opens with no flag and no alert.
- **A plate already inside is not noticed.** `_bind_entry` refuses a *card* that is in an OPEN session.
  Nothing looks for the *plate*.
- **Nothing checks for a printed or on-screen plate** in the backend, the recognizer or the schemas.
- **A photo of a bare plate is accepted.** `main_subjects` falls back to a standalone plate when no
  vehicle is found.
- **Covering the lens already fails.** The capture arrives with no plate, which is `plate_unreadable`,
  and that holds. Only a missing capture, or one marked `inference_failed`, opens the exit (R9).
- **No gate sends images.** `GateEvent` carries an `image_ref`, but nothing defines how a picture
  reaches the platform. No gate camera exists yet; the mock and Unity send no pictures.

---

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. Every exit with a photo on both sides is compared by appearance, whatever the photo's source.
- G2. A clearly different vehicle is held at the exit, and the guard sees why.
- G3. A plate that is already inside raises an alert at the entry.
- G4. A plate counts only when it is on a vehicle of the lane's class, and only when it is the one plate
  in the gate's zone.
- G5. Every hold ends in a recorded answer, and false alarms can be counted from those answers.
- G6. All of it can be shown and tested without a gate camera, from photos and from the simulators.

**Non-goals**
- A real gate camera, its mounting and its firmware. §5.1 defines only what it must send.
- Telling apart two vehicles of the same model and colour. §6 gives the figure.
- Looking plates up in a police or registration database.
- Comparing a vehicle with its earlier visits.
- Training a new model. The shipped encoder is measured first.
- The ceiling box (branch `feat/ceiling-box`).

**Anti-goals** (failures even if everything technically works)
- Honest drivers held so often that guards release without looking.
- A figure measured on public photos quoted as the gate's figure.
- A model failure that strands a driver. FR-1.5 and R9 stay as they are.
- A verdict without a reason next to it.
- Plate or vehicle photos leaving the machine or entering git.

---

## 3. Threats

"Held" means the exit barrier stays closed until the guard acts.

| # | What happens | Caught by | Result | Still missed |
|---|---|---|---|---|
| T1 | A plate is moved onto another vehicle inside the lot | Appearance (§5.3) | Held if clearly different; warned if unsure | A vehicle of the same model and colour |
| T2 | A vehicle enters on a copy of a plate that is inside | Plate already inside (§5.5) | Alert at entry; both held at the exit | A copy whose original is not inside |
| T3 | The thief enters on a copy of the victim's plate, then leaves in the victim's vehicle on the thief's own card | T2's alert, then appearance | Held | Only if the guard cleared T2 wrongly and the vehicles look alike |
| T4 | A plate or a phone is held up with no vehicle behind it | Plate on a vehicle (§5.2) | Unreadable: flagged at entry, held at exit | — |
| T5 | A printed plate or a phone is held in front of a vehicle's own plate | More than one plate, if both can be read | Unreadable, as T4 | The own plate is fully covered: see T6 |
| T6 | A printed plate is fixed over the real one, the same at entry and exit | Nothing in this plan | — | **All of it.** §8's lamp test is for this |
| T7 | A counterfeit made with real reflective film | Nothing, unless T2 applies | — | All of it. §8 does not catch it either |
| T8 | A plate is covered, dirty or bent | Already unreadable (R4) | Held, as today | — |
| T9 | One character is altered with tape, the same at both gates | A registered tag's check, or T2 | As those checks do | An altered plate on a guest card |
| T10 | Characters are altered between entry and exit | Plate comparison (FR-4.5) | Held, as today | The one tolerated confusion of `plates_match` |
| T11 | The camera misreads one side | Plate comparison | Held, as today | — |
| T12 | Two vehicles are in the gate's zone | More than one plate (§5.2) | Unreadable | A second vehicle whose plate cannot be seen |
| T13 | The card is tapped before the photo is ready | The tap waits (§5.1) | Judged normally | — |
| T14 | The camera is switched off or unplugged | R9 | **Opens**, flagged, with an outage alert | The vehicle itself. The user chose this in R9. Waiting at the arm until the photo is old is no longer the same thing (§17) |
| T15 | A held vehicle's driver taps another card whose vehicle is still inside | A hold nobody has answered (§16) | The tap is refused, and the guard is told | A guard who answers "wrong vehicle" and then does not watch the lane |

T6, T7 and T14 are the honest limits. T14 is worth a guard's attention: an outage alert at a gate that
worked a minute ago is itself suspicious.

---

## 4. Approaches

| | A. Compare colour and type only | **B. Send the gate's photo through the recognizer (chosen)** | C. The gate computes and sends the vectors |
|---|---|---|---|
| How | The colour and type already in `GateEvent` | The gate posts one JPEG; the platform analyses it, stores it like an upload, and compares as it does for uploads | The node runs the encoder and sends 768 numbers |
| Contract | No change | One new HTTP endpoint; MQTT is unchanged | `GateEvent` changes; every node must run the same model version |
| Strength | Works in the simulators at once | Compares the look of the whole vehicle; knows whether a plate is on a vehicle; one path for uploads and cameras; the guard gets both photos | Little work for the server |
| Weakness | Colour changes with the light (§6), and the recognizer gives motorbikes no body type, so 50 of the 60 bays would have no usable check | Adds analysis time at the gate; with the recognizer down there is nothing to compare | Vectors cannot be recomputed when the model changes, and the node has to be trusted |

The user chose **B**. A's comparison stays as the fallback for events that carry no photo, which today
means the simulators.

B also matches doc `08` §7, where all four lanes push a JPEG to one shared inference node.

---

## 5. The design

### 5.1 A gate's photo reaches the platform

**Endpoint.** `POST /api/internal/gates/{gate_id}/captures`, multipart: `image` (one JPEG), `event_id`
(UUIDv7 made by the node), and `sim` (default false, for test clients).

**Who may call it.** Each gate has its own token, the hex HMAC-SHA256 of the gate id under a new setting
`GATE_CAPTURE_SECRET`. A gate's token cannot post as another gate, and nothing is stored in the
database. With no secret set the route answers 404, as the simulator's routes do. The secret has the
same 32-character minimum as `SIM_CONTROL_TOKEN`.

**What it does.**
1. Notes that a capture is in progress at this gate, before anything slow.
2. Checks and re-encodes the picture with `recognition_images.prepare`, and stores it under
   `media/recognitions/`, which only the authenticated image endpoint serves.
3. Calls the recognizer, with a gate timeout of 5 s (`gate_analysis_timeout_s`).
4. Stores a `recognitions` row with `origin = camera`.
5. Builds the `GateEvent`, with the direction taken from the gate's own config, and passes it to
   `session_engine.on_gate_event` with the recognition id. `send_to_gate.gate_event_from` does nearly this,
   but it fixes `sim = true`, makes its own event id and uses `main_subjects`. The shared part moves into one
   function that both callers use.
6. Answers `{event_id, session_id}`. At an entry the node can then send the session id with the card
   tap, which MQTT never let it do.

A repeated `event_id` is answered from the first one and creates nothing.

**When the recognizer does not answer** (down, or slower than 5 s), the event carries
`plate_issues = ["inference_failed"]`. The exit opens as R9 says, and the entry is flagged. The photo is
kept with an empty analysis, so the guard can still look at it; such a row is left out of the statistics.

**The tap waits for the photo (P6).** Without this, a tap that beats the analysis finds no capture and
the exit opens as an outage.
- A tap that arrives while a capture is in progress at that gate is set aside and handled as soon as the
  capture is done. This holds for entry and exit.
- At an exit whose gate sends photos, a tap with no capture yet waits up to 5 s for one to start
  (`gate_capture_grace_s`, named `exit_capture_grace_s` until 5c). The wait is skipped while that gate has an
  open `exit_camera_outage` alert, so a dead camera costs 5 s once, not for every vehicle. Since 5c an entry
  does the same (§16).
- The wait must not run inside the MQTT handler. Messages are handled one at a time, so a wait there
  would stop the whole lot's events.
- The state is in memory. The backend runs as one process, and what a restart loses is a tap that is
  seconds old: the driver taps again.

**Which gates.** `nodes.config.sends_images = true` marks a gate that sends photos. Events that such a
gate also publishes over MQTT are dropped with a warning, so one vehicle never makes two sessions. The
flag is false for all gates today, so the mock and Unity are unaffected.

**At a gate a simulator drives** a photo is refused with 409, as R10 does for uploads. `simulator_driving`
must first learn to ignore captures that carry a recognition id. Simulators never send one, and without the
change a test client posting with `sim = true` would lock itself out for five minutes after each photo.

**Speed.** For a photo with one vehicle, the models' times in `ml/reports/2026-11-25-export.md` add up to
0.2 to 0.25 s on this PC, before decoding and colour: well inside 5 s. That report also notes that Windows
slows a process with no window. Measured again on 2026-12-23, the encoder took 67 ms normally and about 750 ms
throttled, which is the likely reason that day's photo runs took 6 to 8 s each. So 5b
starts by measuring the recognizer **in its container**. If the 95th percentile there is above 3 s, 5b stops
until that is solved, because photos would time out and leave as outages.

### 5.2 Which vehicle, and which plate

`main_subjects` takes the largest vehicle in the picture. At a gate that can be the next motorbike in the
queue, or a car passing behind. Gate photos and uploads sent to a gate use a stricter rule instead,
`gate_subject(analysis, lane_class, zone)`, a pure function.

**The zone** is an optional rectangle in the gate's config, `capture_zone`, in fractions of the picture.
It marks the place where a vehicle stops. Without it the zone is the whole picture. A plate is in the
zone when its centre is.

| In the zone | Subject | New issue |
|---|---|---|
| One plate, on a vehicle of the lane's class | that vehicle and plate | none |
| No plate | the largest vehicle of the lane's class, if any | `no_plate`, as today |
| A plate, but not on a vehicle of the lane's class | that plate, no vehicle | `plate_not_on_vehicle` |
| More than one plate that reads as a valid Vietnamese plate, on two vehicles or on one | the vehicle with the widest plate, and that plate | `several_plates` |

- "On a vehicle" means inside its box, grown by 10 %, as in the recognizer's `owner_of`. That rule gives the
  plate to the first box that contains it, usually the largest, so a motorbike standing in front of a car can
  lose its plate to the car. At a gate, when several boxes contain the plate, one of the lane's class wins.
- Only plates with a valid grammar count towards `several_plates`, so a sticker or an advert does not.
- The detector finds the plates of two vehicles, but it was seen to miss a second plate on the same car (4 of 4 places
  tried, 2026-12-24).
- A lane with no class accepts a vehicle of any class.
- Both new values join `PlateIssue`. A plate with any issue is unreadable by the rule in place
  (`event_readable`), so the entry is flagged, the exit is held as `plate_unreadable`, and the guard
  reads the reason. No new kind of hold is needed.
- The chosen vehicle's index is stored on the recognition, and the comparison uses that vehicle's vector.
  Today it always uses the first.
- A setting, `require_plate_on_vehicle` (default true), turns `plate_not_on_vehicle` off if the detector
  proves too weak at a real gate.

### 5.3 Comparing the two vehicles

The verdict stays `match`, `uncertain`, `mismatch` or `unknown`.

**With photos on both sides**, the rules of spec 4 §6.7 stay, with one addition: a colour or a body type
counts as different only when both reads reach their "read" level (`color_read`, `type_read`) and the type
is not `other`. A weak read is no evidence.

**`mismatch` therefore means one of two things:**
- the views agree, or one is unknown, and the similarity is below `appearance_low` (0.70); or
- the colours are incompatible **and** the body types differ.

**Colour alone never holds a vehicle.** A change of light alone made 16 to 33 % of test photos read as an
incompatible colour (§6).

**Motorbikes (P4).** The recognizer gives them no body type, so only the similarity can call a mismatch.
There is no motorbike photo in the project to measure that on, and a motorbike's picture includes its
rider: a raincoat, a passenger or a bag changes it. So a setting, `motorbike_similarity_hold`, starts
**false**. While it is false, a low similarity on a motorbike is recorded as `uncertain`: the barrier
opens and the guard is warned. §7 says when to turn it on.

**With no photo on either side** (the simulators), the colours and types in the events are compared:

| Colours | Types | Verdict |
|---|---|---|
| compatible | same | `match` |
| incompatible | different | `mismatch` |
| one agrees, one does not | | `uncertain` |
| any of the four is missing, or a type is `other` | | `unknown` |

This table applies to motorbikes too, because the simulators do name motorbike types.

If only one side has a photo, the verdict is `unknown`.

### 5.4 The exit decision

`exit_decision` gains two rows. Rows are checked top to bottom, and every row is a test.

| # | Entry plate | Exit plate | Other | Barrier | Recorded |
|---|---|---|---|---|---|
| 1 | readable | readable, differs | any | Hold | `plate_mismatch`, critical, as today |
| 2 | any | any, or no capture | the session has an open "plate already inside" case | **Hold (new)** | `duplicate_plate`, critical |
| 3 | any | no capture | — | Open, but refused while another vehicle is held at this gate unanswered (§16) | outage, as today (R9) |
| 4 | unreadable | any capture | — | Hold | `plate_unreadable`, as today (R4) |
| 5 | any | unreadable | — | Hold | `plate_unreadable`, as today (R4) |
| 6 | readable | matches | `mismatch` | **Hold (was: open)** | `appearance_mismatch`, critical |
| 7 | readable | matches | `uncertain` | Open | flagged, warning, as today |
| 8 | readable | matches | `match` or `unknown` | Open | nothing new |

- **Row 6 replaces ruling P4 of spec 4**, by the user's decision U3. Its reason, that the encoder sees two
  white sedans as alike, still holds: it makes the check miss some swaps, not hold honest drivers.
- **Row 2 stands above the outage row.** The case was opened by something seen at the entry, not by a
  failed model, so FR-1.5 is not broken, and switching off the exit camera does not get round it.
- "Entry plate" is still the expected plate of spec 4 §6.6, which a registered tag can supply.
- The reasons behind the verdict ("Colours differ (red, black)", "Similarity 0.58") are stored on the
  session as they were at the decision.
- The verdict is worked out for every exit with a photo, even when an earlier row decides. The guard then sees
  everything that was found. This matters in T3: the plate is genuine there, and only the comparison with
  the entry photo shows the theft.
- As today, only a release opens a held barrier (FR-4.13). A force-close ends the session and sends no
  command to the gate.

### 5.5 A plate that is already inside

**When it is checked:** when an entry becomes OPEN (the card tap), and again whenever staff type or
correct an entry plate.

**What is compared:** the session's expected plate (§5.4) against the expected plates of the other OPEN
sessions, with `plates_match`. Simulated sessions are compared only with simulated ones, and real with
real. A session with no expected plate is not compared.

**On a hit:**
1. The barrier opens. An entry is never blocked, and the honest driver may be the second to arrive.
2. A **case** is recorded for each pair: the earlier session, the later session, and for each of them whether
   it has been checked. With three vehicles on one plate there are three cases.
3. The session that was checked is flagged for review. The other one's flag stays as it is, and its case puts it
   in the review queue. One `duplicate_plate` alert (warning) names the sessions, their gates and their entry
   times.

**A session is held at the exit while any open case has it unchecked.** A pair gets at most one case, ever, so
confirming the plate again in the review queue does not reopen a settled one.

**How a case ends:**

| What the guard finds | What the guard does | Effect | Recorded as |
|---|---|---|---|
| The earlier vehicle left long ago and its session was never closed | Force-closes the stale session | Its cases close; the other vehicle is free | `stale_session` |
| One plate was misread | Corrects that plate | Cases whose plates no longer match close | `misread` |
| This vehicle is the right one, seen while it is parked | "Checked: right vehicle", with a note | This session is checked; the other stays held | open until the other is decided |
| This vehicle is the wrong one | "Wrong vehicle" (§5.6) | This one stays held; the other is checked, because its driver is the honest one | `copied_plate` |
| Both turn out to be right | Checks or releases both | The case closes | `both_right` |

### 5.6 What the guard sees and does

The "Held at exit" panel stays where it is, on the live overview and at the top of the review queue.

```
Held at exit                                                          [1 held]
┌──────────────────────────────────────────────────────────────────────────┐
│ Session 4412  [Vehicle looks different]  gate-car-out  Held for 1 min     │
│                                                                          │
│   Entry 08:12                         Exit 17:40                         │
│   ┌────────────────────┐              ┌────────────────────┐             │
│   │   photo            │              │   photo            │             │
│   └────────────────────┘              └────────────────────┘             │
│   51K-123.45  readable                51K-123.45  readable               │
│                                                                          │
│   Why: Similarity 0.58 (below 0.70) · Colours differ (red, black)         │
│                                                                          │
│   Note [______________________]                                          │
│   [ Right vehicle: open ]     [ Wrong vehicle: keep closed ]             │
└──────────────────────────────────────────────────────────────────────────┘
```

**Every hold asks the same question: may this vehicle leave with this driver?** The two buttons are the same
for all four hold reasons, including the two that exist today. One question is easier to learn than four, and
each hold then counts towards the rates of §7.5.

- **Right vehicle: open** is today's Release. It also records the answer `right_vehicle`.
- **Wrong vehicle: keep closed** records `wrong_vehicle`. The barrier stays closed and the card stays on
  screen, marked "Wrong vehicle". From there the guard can *undo* a mis-click, or *open with a note*, for
  example when the owner turns up. Opening with a note keeps the answer `wrong_vehicle`, so a true alarm is
  not counted as a false one.
- A **"Plate already inside"** hold adds the other session: its entry photo, gate and time, and a link. It also
  tells the guard what to do: "Another vehicle is inside on this plate. Compare with this card's entry photo
  and check the registration papers." In T3 the thief sits on the genuine vehicle, so the plate and the vehicle
  agree; only this card's entry photo gives it away.
- A vehicle that was only warned about has already left. The review queue shows the same photos, the reasons
  and the same two answers, without a barrier.
- A case from §5.5 can be settled from the review queue while the vehicle is still parked. That is the
  normal way: the driver then does not wait at all.
- Without a photo, as in the simulators, the panel shows the colour and type of each side in its place.
- Viewers see everything and can press nothing, as today. The labels stay in English, like the rest of
  the dashboard.

### 5.7 The simulators

Both simulators must keep running with nobody at the screen.

- **Two scenarios in the mock and in Unity:**
  - *swapped vehicle*: the exit event keeps the plate but reports another type and an incompatible colour;
  - *copied plate*: a vehicle enters on the plate of one of the same class that is parked. Both are then
    held.
- **The total number of holds must not grow.** The mock already holds about 14 vehicles an hour: three or four
  for differing plates, the rest for unreadable entries (spec 4 §6.9). Each blocks its lane for one to two
  minutes. The design's reviewer simulated the mock's journeys with a simplified backend: four more holds an
  hour took the mean motorbike exit queue from about 12 to about 28 vehicles, still growing after six hours.
- So the new scenarios take their share from `EXIT_PLATE_MISMATCH`, which goes from 0.010 to 0.005. Swapped
  vehicles get 0.002 and copied plates 0.0015, which counts twice. All three can be raised for a demo.
- The simulated guard already releases a held vehicle after 60 to 120 s and needs no change.
- A simulator's release records no answer (P5), so it never counts in a rate.
- Unity shows no visual difference; only the events change.

### 5.8 Data, settings and retention

**Schema**, in migration `0008`:

| Where | What |
|---|---|
| `ExitHoldReason` | `appearance_mismatch`, `duplicate_plate` |
| `AlertKind` | `duplicate_plate` |
| `PlateIssue` | `plate_not_on_vehicle`, `several_plates` |
| `ExitVerdict`, new | `right_vehicle`, `wrong_vehicle` |
| `duplicate_plate_cases`, new | the earlier and the later session (unique together), a "checked" mark for each, when it opened, the outcome, who closed it and when |
| `sessions` | `appearance_reasons`, `exit_verdict`, `exit_verdict_by`, `exit_verdict_at` |
| `recognitions` | `origin` (`upload` or `camera`), `subject_vehicle`, `subject_plate` |

**API:** the capture endpoint (§5.1); a new `POST /api/v1/sessions/{id}/exit-verdict`, which also undoes an
answer; a new `POST /api/v1/sessions/{id}/duplicate-checked`; the release body and `SessionOut` extended. The
last three are for operators and are audited.

**Settings:** `motorbike_similarity_hold` and `require_plate_on_vehicle` join `RecognitionSettings` and its
page. The two waits of §5.1 are environment settings.

**Retention.** The sweep deletes unlabelled recognitions after 30 days. It must skip any that belong to an
OPEN session. Otherwise a vehicle parked for longer than that loses its entry photo and leaves unchecked.
Camera photos otherwise follow NFR-9 as uploads do.

**The recognition page** lists uploads by default, with a filter for camera photos. The Evaluate tab never
mixes the two: a figure from phone photos and one from a gate are different figures.

---

## 6. What false alarms cost honest drivers

A false hold costs one driver a wait for the guard, and everyone queuing behind the same wait. How long
that is has never been measured. The platform stores the exit capture's time and the release time, so §7
measures it.

**What a first measurement says.** The shipped models were run on public roadside car photos (VTID2). They
are **not gate photos and contain no motorbikes**, so these figures show the direction, not the gate's rate.
Appendix A has the method.

| Compared | n | Held | Warned | Passed |
|---|---:|---:|---:|---:|
| The same car, two nearly identical frames | 78 | 0 | 3 | 75 |
| The same photo with its light changed | 50 | 0 | 12 | 38 |
| Two different cars | 3003 | 49.8 % | 43.3 % | 6.9 % |
| Two different cars, same body type and colour name | 209 | 2.9 % | 42.1 % | 55.0 % |

- **No honest car was held, but 78 pairs is few.** The 95 % interval for "0 of 78" still reaches 4.7 %, and
  near-identical frames are easier than a morning and an evening photo.
- **More than a third of random swaps are held, and most of the rest are warned.** The table was measured
  before plan 5a stopped counting weak reads that differ (§5.3), so its "49.8 %" is no longer today's figure.
  With the rules as built, two different cars are held in 35.4 % of the pairs, warned in 45.0 %, passed in
  18.0 % and not compared in 1.5 % (16,770 pairs of 130 cars,
  `ml/reports/2026-12-24-gate-pairs-vtid2-new-colours.md`, again public photos and not a gate's).
  Before the colour fix of 2026-12-24 it was 37.3, 47.8, 13.4 and 1.5 %. A thief who picks a vehicle of the same type and colour is usually
  not held. This check raises the cost of a swap; it does not end them.
- **The detector missed the car in 6 of 152 small, tightly cropped photos.** Under P2 each miss at an exit
  would hold an honest driver. That is why the gate's picture has to show the whole vehicle, and why §7
  measures this first.

**True alarms are rare, so most alarms will be false.** A UK police study compared make, model and colour
with the register on 130,000 camera images. It flagged 1,237, of which 35 were of real interest. A car
park is likely to see the same pattern. The guard's screen must make "right vehicle" a two-second answer.

| Check | Who is wrongly stopped | How often |
|---|---|---|
| Appearance, cars | Cars whose look changed: a cover, a roof load, headlights at night | Unknown at a gate; 0 of 78 above |
| Appearance, motorbikes | Riders who put on a raincoat or carry a passenger | Unknown; warns only until measured |
| Plate already inside | A driver whose earlier session was never closed, or whose plate another vehicle was misread as | Should be rare; usually settled before the driver returns |
| Plate not on a vehicle | A vehicle the detector misses | Unknown at a gate |
| Several plates | A vehicle followed too closely, if `capture_zone` is not set | Depends on the camera's position |

---

## 7. Measuring each check

### 7.1 What exists and what is missing

| Check | Data in the project | Missing |
|---|---|---|
| Appearance, cars | VTID2: the same car in consecutive frames | The same car hours apart, at a gate |
| Appearance, motorbikes | **Nothing** | The same motorbike at two times, with and without rider changes |
| Plate on a vehicle | VTID2 (cars, small crops) | Whole-vehicle photos from the gate's position |
| Several plates | Nothing | Photos of a queue at a gate |
| Plate already inside | Needs no photos: tests and the simulators cover the rule | How often real sessions are left open |
| Lamp test (§8) | Nothing | A camera, a lamp, and real, printed and on-screen plates |

### 7.2 The set to collect

**Motorbikes come first**: they fill 50 of the 60 bays and have no data at all. A phone is enough to start.

- For each vehicle, two photos of the rear, at least an hour apart or in clearly different light, the whole
  vehicle visible and the plate readable. About half with a rider, and some with the rider changed.
- **Goal: 130 motorbikes, then 130 cars.** With 130 pairs and no false hold, the 95 % interval ends at 2.9 %.
- Different-vehicle pairs come free: any two vehicles in the set make one. Pairs of the same model and
  colour are marked by hand and reported on their own.
- With the owners' knowledge. The photos hold plates and faces: they stay on the machine and never enter
  git.

### 7.3 The measuring tool

A script takes a list of pairs (two files, same or different, the class, same-model or not), runs the
recognizer and the **shipped** comparison rules, and writes a report to `ml/reports/`:
- held, warned and passed, for same and for different vehicles, with Wilson 95 % intervals;
- the same by class, and for same-model pairs;
- how often no vehicle is found around a readable plate;
- a table of false holds against catches for other values of `appearance_low`.

A threshold is chosen on one half of the vehicles and reported on the other half.

**As built in 5c,** `ml/spl_ml/datasets/gate_pairs.py` makes the list of pairs, from folders of the user's own
photos (`own`) or from public ones (`vtid2`), and `ml/spl_ml/eval/gate_pairs.py` reads the photos and writes the
report. The first report, `ml/reports/2026-12-24-gate-pairs-vtid2.md`, is on public photos of cars. It shows how
often two different cars are held, and gives no rate of false holds: most of its 130 pairs of the same car
are one camera frame saved twice. It has no motorbike. It was measured again after the colour fix of the same day
(`2026-12-24-gate-pairs-vtid2-new-colours.md`). `ml/README.md` says how to take the photos and run both.

### 7.4 When a check may hold

| Check | Condition |
|---|---|
| Appearance, cars | On from the start (U3), on the figures of §6; confirmed with 130 car pairs before a real gate depends on it |
| Appearance, motorbikes | Off until at least 130 motorbike pairs give an interval that ends at or below 3 % false holds. The admin turns it on |
| Plate on a vehicle | On; checked with whole-vehicle photos before a real gate depends on it, with the same 3 % line |

If a class cannot reach the line, it keeps warning only, and the report says so.

### 7.5 In use

From the guards' answers the platform counts, per class and per check: how many vehicles were held or warned
about, how many of those were the right vehicle (a false alarm), and how long a hold lasted. For a plate
already inside, the case's outcome is counted instead: `stale_session`, `misread` and `both_right` are false
alarms, `copied_plate` is a true one. The two new plate checks are told apart by their `PlateIssue`.

These figures join the Evaluate tab in two groups that are never added together: real gate traffic, and uploads
sent to a gate. Before a camera exists only the second has numbers. The mock and Unity are left out: nobody
answers for them.

---

## 8. Printed and on-screen plates: later, with a real camera

**Why not in software now.** No paper was found on fake plates at gates. The nearest work is on photographed
screens and identity cards:
- a detector of photographed screens scored 94.5 to 99.8 % on the data sets it was trained on, but 57 to 82 %
  on others;
- in a 2024 competition on fake identity cards, the best submitted system still had an equal error rate of
  about 22 %.

A detector trained here on a handful of home-made fakes would look good in a report and fail at a gate.

**What should work: a lamp test.** Vietnamese plates carry a retroreflective film that sends light back to
its source. Paper, tape and phone screens do not. The gate takes two photos a moment apart, lamp on and lamp
off, and compares how much the plate's background brightens against the bodywork around it.

- **Hardware:** the 850 nm lamp is already in doc `07` (G3). It must sit close to the lens, and the camera
  must see 850 nm, so its infrared filter must be out during the test.
- **It misses** a counterfeit made with reflective film (T7) and a real plate on the wrong vehicle (T1).
- **It can fail honestly** on a dirty or worn plate, in strong sun, or when the picture is overexposed.
- **Data needed:** at least 100 real plates by day and by night, 50 printed plates, 20 on-screen plates and
  10 on reflective film.
- **Order:** warn only at first; hold only under §7.4's condition.

This gets its own design once a camera has been chosen. §5.1's endpoint takes one photo; a second one can be
added then.

---

## 9. Testing and acceptance

**Tests.** Every row of the tables in §5.2, §5.3 and §5.4 is a test of a pure function. Database tests
cover:
- the capture endpoint: a good photo, a wrong token, a repeated `event_id`, the recognizer down, a gate a
  simulator drives;
- a tap before, during and after the analysis, and a tap with no capture;
- each way a §5.5 case ends, and two sessions changing at the same moment;
- the two answers of §5.6, the undo, and the note required to open after "wrong vehicle";
- three sessions on one plate, and a plate confirmed again after its case was settled;
- the retention rule.

**Acceptance**, on a throwaway stack, never the live one:
1. `check.py` passes every gate.
2. Photos posted to the endpoint as a gate: the same car goes out; a different car with the same plate is
   held, with reasons; a bare plate is held; a photo with two plates is held. The same plate on another car
   is made by typing the entry plate, as plan 4d's acceptance did.
3. A tap sent before the analysis ends is judged on the photo.
4. The time from photo to barrier command, p95 over 100 photos, reported against NFR-2's 1.5 s. Missing 1.5 s
   does not block the merge, since no real gate depends on it yet; missing §5.1's 3 s does.
5. The mock runs 30 minutes at the default shares, and its exit queues are no longer than those of `main` over
   the same time. A second run with the shares raised shows both scenarios held, explained and released.
6. The panel and the review queue are checked in a browser, in both themes.
7. The measuring tool runs on the public car pairs and writes a report that says they are not gate photos.

The motorbike set (§7.2) is the user's to collect and does not block the merge. Until then the motorbike
hold stays off.

---

## 10. Docs and rollout

**Docs.** Doc `01` §4.5 and its failure table. Doc `02`: FR-4.5, FR-4.11 and FR-4.13 amended, and new
requirements for the plate already inside, the gate's photo, the plate on a vehicle and the guard's answer.
Doc `03` §6.2 and §9. Doc `06` §4.2, §5 and §7. Doc `08` §7. `platform/README.md`. Each gets a
revision-history row.

**Rollout**, only with the user's word: back up, run migration `0008`, rebuild the backend, the frontend and
the mock. `GATE_CAPTURE_SECRET` stays unset until a camera exists. Sessions already open are not checked for
duplicates after the fact.

**Rollback:** release every held session, downgrade to `0007` (which drops the duplicate cases), redeploy the
previous images. The downgrade refuses while a session is held for one of the new reasons.

---

## 11. Plan shape

| Plan | Contents | Works without a camera |
|---|---|---|
| **5a** Rules and guard | §5.3 to §5.7, their part of §5.8, the counts of §7.5 for uploads | Yes: uploads and simulators |
| **5b** The gate's photo | §5.1, §5.2, retention, the camera filter | Yes: photos posted by a test client |
| **5c** Measuring | §7.3, the first report, docs and rollout | Yes; the motorbike report waits for photos |
| Later | §8 | No |

5a comes first because it closes the gap for everything the platform can already see. 5b depends on 5a, and
5c on both.

---

## 12. Risks

| Risk | Answer |
|---|---|
| Guards release without looking, because most alarms are false | Reasons and both photos on one card; the rate is counted (§7.5); the threshold moves on evidence |
| The motorbike hold never reaches 3 % | It keeps warning; the report says so. A model trained on motorbikes would be the next step |
| Analysis is too slow at a gate | Measured first in 5b, with a stop at 3 s (§5.1); past 5 s the exit opens as R9 says, with an outage alert, so it is never silent. Doc `08` §7 already expects an accelerator on a Pi |
| Two vehicles in the picture hold honest drivers | `capture_zone` per gate; set when the camera is mounted |
| Stale sessions raise "already inside" for regular drivers | The alert comes at the entry, hours before the exit; force-close clears both |
| A thief cuts the camera's power (T14) | The outage alert, unchanged. Holding during an outage would reverse the user's R9 |

---

## 13. Left to the builder

- Names of functions, files and event fields not named here, and the split of `session_engine.py` if it
  helps.
- How the waiting tap is held in memory, within §5.1's rules.
- Lock order when two sessions change together, as long as two can never block each other.
- The wording of alerts and labels, in the style of the existing ones.
- Where the measuring script lives.

---

## 14. Clarified while planning 5a

Added on 2026-12-23, after the approval. None of these changes a decision of §1.1.

- **Two migrations.** `0008` holds what 5a needs. The `recognitions` columns and the two `PlateIssue` values of
  §5.8 come with 5b, in `0009`.
- **A case that was closed as `copied_plate` still holds the vehicle that was marked wrong** (§5.5), so marking
  it while it is parked stops it at the exit. For the same reason its undo reopens the case.
- **A `misread` case reopens** if staff change the plate back and the two match again. §5.5's "at most one case,
  ever" still holds: it is the same case.
- **Confirming a plate the model could not read also starts the check of §5.5**, since the plate is known only
  from then on.
- **A case has no outcome when no person decided**, for example when the simulated guard released both vehicles.
- **The simulated guard cannot open for a vehicle an operator marked wrong.** The simulator's own 180 s limit
  clears the lane.
- **Two guards answering at once:** once a vehicle has been released, "Wrong vehicle" is refused with a message,
  because the barrier has already opened. Answers after leaving (§5.6) are for vehicles that were only warned about.
- **Without photos, the two cameras' reads are compared** (§5.3), not a colour or type that staff corrected.
- **The motorbike rule of §5.3 applies when both vehicles are motorbikes.** A car against a motorbike counts as
  a body type that differs, whatever the reads, and the reasons say which is which. It holds when the similarity
  is low or the colours differ too; seen from different sides in compatible colours it only warns. Plan 5b
  decides whether it always holds, once the platform picks the vehicle by the gate's lane: until then a car
  behind a motorbike could be compared in its place.
- **"The vehicles look alike" needs something that says so** (added after the final review of 5a). When the two
  photos show different sides, the similarity is not used, so the verdict is `match` only when the colours are
  compatible or two strong reads of the body type agree. Otherwise it is `uncertain`: a warning.
- **A stale session is closed from the review queue** (§5.5, first row): "Not in the lot: close this session", with
  a second click, because it charges the fee and cannot be undone. It opens no barrier.

---

## 15. Clarified while planning 5b

Added on 2026-12-23, after the approval. None of these changes a decision of §1.1.

- **The recognizer's speed (§5.1) was measured in its container first** (Appendix C). One picture at a time it stays
  under the 3 s stop (p95 1.67 s), so 5b goes on. It handles one picture at a time, so four gates taking a photo in
  the same second can push the last one past the 5 s limit (p95 5.7 s). That photo then counts as not analysed: an
  exit opens and is flagged, as with a dead camera. NFR-2's 1.5 s is likely to be missed on this PC.
- **A car against a motorbike always holds** (left open in §14). The vehicle is now chosen by the lane, so the classes
  differ only when a card enters by one class's lane and leaves by the other's.
- **The same number twice in one picture is one plate** (§5.2). Trucks and pickups also carry their number painted on
  the body. `several_plates` counts different numbers.
- **No plate in the zone:** "the largest vehicle of the lane's class" is the first one the recognizer lists.
- **With `require_plate_on_vehicle` off,** a plate beside the vehicle is accepted, but no vehicle is chosen, so the two
  vehicles are not compared.
- **A photo from a gate without `sends_images` is refused.** Such a gate's MQTT events still make sessions, so one
  vehicle could make two. A script switches a gate on or off, sets its zone and prints its token.
- **Photos of one gate are handled one at a time,** so the same photo sent again while the first is being read gets the
  first one's answer.
- **A tap also waits while the photo is still being uploaded.** An upload may take 10 s and a tap waits 20 s at most in
  all. The same card tapped again while it waits is dropped.
- **The photo's time is its arrival at the platform.**
- **`subject_plate` counts through all plates of the picture.** Uploads sent to a gate before `0009` get
  `subject_vehicle = 0`, the vehicle they were compared by until then.
- **A gate camera's photo cannot be sent to a gate** from the Recognition page.

**Settled while building 5b (2026-12-24).** The first three points replace the wait described in §5.1.

- **Taps are judged one at a time for the whole lot.** The check for a plate that is already inside has no lock of its
  own, so two taps judged at once could let one copied card in twice.
- **The 5 s wait starts when the tap's turn comes,** and the question "is a photo still to come?" is asked again after
  every photo that ends. The limit of 20 s in all stays.
- **A photo of the vehicle before must not judge the next one.** A camera may take a second photo of a vehicle that is
  driving off, and a slow photo may arrive after its own tap was let out as an outage. Nothing in such a photo says
  whose it is. So a tap whose newest photo does not show the plate its card expects, or was not analysed, waits up to
  5 s for a newer photo, and is then judged on the newest there is. A left-over photo can make the next vehicle wait. It
  cannot open the barrier for it. The price is that a vehicle that will be held anyway is held up to 5 s later, and that
  the first vehicle at a recognizer that has stopped waits 5 s more: its outage alert spares the next ones.
- **A photo that was not analysed does not hide the one before it.** When the exit would be judged on a failed photo,
  the newest one that was analysed takes its place if it shows the plate the card expects, and the tap does not wait.
  Without this, a second photo that fails would let a held vehicle out as an outage. An older photo behind that one is
  not looked for: the car that was seen last is not the one it shows. A failed photo that came after the tap is used
  only when there is no other.
- **A vehicle that is already held does not wait for a photo that has not begun:** only a release lets it out.
- **The photo of a vehicle that is still inside is kept** past the 30 days, until its session ends (§5.8).

---

## 16. Decided while planning 5c

Added on 2026-12-24. **The first two points were asked of the user, who chose them that day.** The first changes R9.

- **A second card does not open for a held vehicle** (T15). A held vehicle's photo belongs to its session, so another card
  tapped in front of it found no photo, counted as a dead camera, and opened the barrier. Now a tap without a photo, or
  with one that was not analysed, is refused while another vehicle is held at that gate and no guard has answered for it
  since the hold began. The tap changes nothing on the card's own session: its owner's vehicle is still parked. The guard gets a
  `card_while_held` warning. Once the guard has answered, right or wrong, R9 is back as it was. The price: when the
  camera is really dead at that moment, the vehicles behind also wait for the guard, and the held vehicle was blocking
  them already. Simulated holds refuse only simulated taps.
- **An entry waits for its photo as an exit does,** at most 5 s, and then opens. Before, a driver who tapped early went in
  without a plate and was held at the exit. When the wait finds no photo that was analysed, one `entry_camera_outage`
  warning per gate tells the staff, and the next vehicles do not wait. The setting is now `gate_capture_grace_s`.
- **A second photo of one vehicle never gives its plate to the next one.** A photo whose plate is that of the vehicle that went
  in through this gate at most 30 s before makes no session. When a card opens a session, the older photos waiting at that
  gate go with it, and so does a newer one with the same readable plate. When either plate was not read, nobody can tell whose
  photo it is, so the next tap waits up to 5 s for a newer one and takes the newest there is. Only a photo from before the tap
  can be of the vehicle before: one that began after the tap is of the vehicle that tapped, so the tap waits no longer.
- **A photo that began within 5 s after the last vehicle's tap may be of that vehicle, whatever plate it shows:** its own late
  photo, or a second one that was misread. The next tap waits for a newer one then too. Before, one vehicle that went in on a
  wrong plate handed the mistake to every early driver behind it. The price: a vehicle photographed so soon behind another
  waits up to 5 s when it taps after its photo, and goes in on a further photo that comes meanwhile, even one without a plate.
- **A photo that was not analysed does not hide the good one before it,** as at the exit (§15). The tap takes the newest one that
  was analysed, if that is certainly not of the vehicle that went in before. The failed one is retired with it, and no outage is
  reported. Otherwise the vehicle goes in on the failed one, without a plate. A second photo that was analysed and shows no
  readable plate stays the newest and is used: it may be of the next vehicle, and a wrong plate that nobody reviews is worse
  than none.
- **What counts as an answer.** Only one given after the hold began, which its own alert marks; no column was added. "Wrong
  vehicle" marked while the vehicle was still parked says nothing about the vehicle at the arm. Marking "wrong" again on a
  vehicle that is marked already changes nothing, so at the exit the guard undoes the mark and marks again, releases the
  vehicle, or force-closes its session.
- **A hold has no age limit.** Opening the barrier by hand lets the vehicle out but leaves its session open and held. Until staff
  answer or close it, taps without a photo are refused at that gate, and each alert names the session.
- **During an unanswered hold with a dead camera** each tap waits its 5 s, because a refused tap raises no outage alert. Of two
  vehicles on one plate, the first is held and the second is refused, not held.
- **Who does not wait at an entry:** a card that is refused anyway (blocked, lost, already inside) and a tap at a full lot. One
  photo that was not analysed does not make an entry wait for a newer one. An exit does wait then.
- **Real and simulated stay apart at an entry too.** Only sessions of the same kind as the photo or the tap count as the vehicle
  that just went in, and only those are retired. A real tap takes a real photo before a newer upload, which is always
  simulated. An upload that waits alone is still taken.
- **A working entry camera is not reported as dead.** There is no `entry_camera_outage` when the gate's newest camera photo was
  analysed and came after the last vehicle went in: the lot was full, the tap came more than 60 s after the photo, or it was a
  second photo of the vehicle before. The price: a camera that dies right after such a photo is reported one or two vehicles
  later.
- **The backend warns at its start** when gates are set to send photos and `GATE_CAPTURE_SECRET` is not set.
- **What this does not solve.** A second photo in which the plate is read wrongly, one character off, counts as a new vehicle:
  its own vehicle goes in on it when it came before the tap. The first driver after a vehicle that was photographed and turned
  away gets that one's plate when he taps before his own photo, or when his own photo was not analysed, and is held at the exit.
  A second photo without a readable plate hides the good one before it.
  A copied plate that goes in right behind the original, at the same gate within 30 s, gets no plate at the entry and is
  held at the exit as unreadable, without the "already inside" alert.
  And, older than 5c: a tap more than 120 s after the exit photo found no photo, counted as a camera outage, and opened the
  barrier, although the wrong plate was read. The user settled this one after 5c (§17).
- **The measuring tool lives in `ml/`** and imports the platform's own rule functions. It takes a list of pairs; a second
  command makes the list from folders of photos. The first report uses public photos of cars and says that it decides
  nothing at a gate.
- **What the 130 of §7.4 counts.** Pairs that could not be compared do not count. The plate check is judged by vehicles, not by
  photos. Choosing a new `appearance_low` on one half and proving it on the other needs about 260 vehicles.
- **Rollout and rollback.** 5c has no migration. Before the rollout, look for real sessions that are open, held and unanswered:
  each refuses taps without a photo at its gate. Older code cannot load alerts of the kinds `card_while_held` and
  `entry_camera_outage`, and its alert list then fails: delete them before going back to an older backend, or before a
  downgrade below `0009`.

---

## 17. Decided after plan 5c: a card tapped long after the exit photo

Added on 2026-12-24. **The user chose the rule that day,** from the three ways below. It changes the exit, not the entry.

**The fault.** An exit looked for its photo at most 120 s before the tap. The camera reads the wrong plate, the driver waits
121 s at the arm and taps: no photo was found, so the tap counted as a camera outage and R9 opened the barrier. An honest
driver who looked for the card that long left with a false outage alert and a flagged session. The fault is older than plan 5.

**The ways considered:**

| Way | Wrong plate, late tap | Its price |
|---|---|---|
| **1. The newest photo counts, however old it is (chosen)** | Held | A leftover photo can hold one vehicle that has no photo of its own |
| 2. The same, up to 30 minutes | Held, then opens | The same price for 30 minutes, and a thief who waits 30 minutes |
| 3. The barrier opens as before, and the guard is told while a vehicle stands there without a card | Opens | A guard who does not look |

**The rule.** At an exit whose camera sends photos, when the gate's newest photo belongs to no session, the tap is judged on it
as if the driver had tapped right after it. The 120 s count from that photo then, not from the tap. So every rule of §15
holds for a late tap too: a wrong plate waits up to 5 s for a newer photo and is then held, a right plate opens at once
without an alert, and a photo that was not analysed gives way to the one before it if that shows the expected plate.

- **Only the newest one.** Once a vehicle has left or is held on it, the next vehicle has no photo, and what lies behind it is
  not looked for beyond the 120 s. So a dead camera still costs one wait and one alert, however many photos nobody used.
- **Only the camera's own photos,** real or simulated as the tap is. An upload or a test client's photo that is older than 120 s
  stands in for nothing. One that failed after the tap is not the newest.
- **Gates whose camera sends no photos** look back 120 s as before. Their captures come from the simulators.
- **Not kept: "after the last vehicle had left".** The first idea asked that the photo be newer than the last exit. A motorbike
  that is photographed while the one before it is still held would then get out by waiting: that one's release comes after its photo.
- **A leftover is not put aside because it shows the plate of the vehicle before.** Within 120 s it never was (§15), and a
  copied plate would make use of it.
- **The guard is told how old the photo is.** When it is older than 120 s, the alert of the hold ends with "The photo was taken
  3 h before the tap and may show another vehicle."

**The price.** A photo is left over when a vehicle is photographed and backs out, when the guard opens the barrier by hand, or
when the camera photographs a vehicle once more as it drives off or after it has left. If the next vehicle's own photo does not
come, that vehicle is judged on the leftover and most likely held. The guard sees another vehicle in the photo and opens. Each
leftover costs at most one such hold, which counts as a false alarm in the gate checks. A camera that dies right after one is
reported a vehicle later. In the first 120 s all of this was so before.

**The clock.** A node's clock that is fast no longer hides the photo from an exit. One that is more than 30 s slow still does.

**What this does not solve.** A vehicle that was photographed, lets another one leave on a newer photo, and comes back to the arm
without being photographed again finds no photo after 120 s and leaves as in an outage. A camera that works photographs whoever comes to the
arm. And as before, a photo that was not analysed opens for a wrong plate when it is the newest one before the tap.

**A leftover of the right vehicle hides an unplugged camera (T14).** A thief has his own vehicle photographed at the exit, backs it out,
unplugs the camera, and taps his card with another vehicle: the leftover shows the right plate, and the barrier opens without the
outage alert and without a flag. Before, he got out too, but the alert was raised once the leftover was older than 120 s. Flagging every exit on
an old photo would show it, at the price of a flag on every honest driver who looks for the card.

**Rollout and rollback.** No migration, no setting. Every gate is off today, so nothing changes until a camera is switched on.

---

## Appendix A. The measurement of 2026-12-23

Throwaway scripts, not in the repository, run on the shipped ONNX models and the shipped comparison rules at
`03e4603`.

- **Photos:** VTID2, 4,793 roadside photos, each already cropped to one vehicle. The appearance figures use
  the four car folders; motorbikes appear only among the unlabelled `Other` photos, which were left out.
- **Same car:** pairs within 4 bits of each other in a 64-bit perceptual hash and in the same folder. These
  are mostly consecutive video frames. Plan 4b looked at 16 such pairs by eye, and one was two different
  cars.
- **Light changes:** made in software (dusk, bright, warm, cool) on 13 photos, so the 50 comparisons are not
  independent.
- **Different cars:** every pair among one photo from each of the 78 same-car pairs.
- **Similarity:** same car, 5th percentile 0.960; after a light change, 0.921; different cars, median 0.695
  and 95th percentile 0.823.
- **Colour alone:** incompatible in 15 of 400 same-car pairs (3.8 %), and after a light change in 66
  (dusk), 58 (bright), 32 (warm) and 32 (cool) of 200 photos.
- Power throttling (§5.1) slowed these runs; it does not change their results.
- For the appearance runs the vehicle box was the whole photo. The detector ran separately on 152 photos and
  found no vehicle in 6.

## Appendix B. Sources

- N8 PRP, West Yorkshire Police and University of Leeds, *ANPR* report on false plates:
  <https://www.n8prp.org.uk/wp-content/uploads/sites/315/2021/10/ANPR-final.pdf>. Its breakdown of the 1,237
  flagged images does not add up as printed, so only the totals are quoted.
- *Domain Generalized Recaptured Screen Image Identification Using SWIN Transformer*:
  <https://arxiv.org/html/2407.17170v2>
- *First Competition on Presentation Attack Detection on ID Card*: <https://arxiv.org/html/2409.00372v1>
- On plates and infrared light: <https://uhra.herts.ac.uk/handle/2299/12526>
- Plate material under QCVN 08:2024/BCA, from a news summary, not the regulation's own text:
  <https://lsvn.vn/quy-chuan-ky-thuat-quoc-gia-ve-bien-so-xe-a151047.html>

## Appendix C. The recognizer's times in its container

Measured on 2026-12-23 on this PC (16 logical processors) while the live stacks ran, in a separate container of the
image the live stack uses, through its HTTP endpoint. Throwaway scripts, not in the repository.

- **Pictures:** 100 frames of 1920 × 1080 made from VTID2 photos, 60 with one photo in the frame, 25 with two and 15 with
  three, each with a synthetic plate added; and six of 4000 × 3000. Many VTID2 photos show further vehicles behind. They
  are not gate photos.

| Case | Pictures | Median | p95 | Longest |
|---|---:|---:|---:|---:|
| one after another | 100 | 1.17 s | 1.67 s | 2.11 s |
| — one vehicle found | 36 | 0.71 s | 1.10 s | 1.17 s |
| — five vehicles found | 8 | 1.56 s | 2.11 s | 2.11 s |
| 12 megapixels | 6 | 1.02 s | 1.56 s | 1.56 s |
| two at once | 25 | 1.89 s | 2.74 s | 2.79 s |
| three at once | 25 | 3.02 s | 4.29 s | 4.31 s |
| four at once | 34 | 4.13 s | 5.73 s | 5.76 s |

The image encoder takes most of it (median 0.68 s of 1.16 s), and its time grows with the number of vehicles found, so a
camera that sees only its own lane is also faster.
