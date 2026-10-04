# Motorbike lot — design

**Date:** 2026-09-09
**Status:** awaiting review
**Supersedes nothing.** Extends docs `01`–`07` and the Unity design of `2026-09-08`.
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§2.1, §3.3, §5.1, §11)

---

## 1. What this changes, and why it is a scope change

Doc `01` §1 lists *"Motorbikes and mixed 2-wheel/4-wheel lots"* under **Out of scope
(Phase 1)**. This design moves them in scope and makes them the primary case: 50
motorbike bays and 10 car bays.

That is the right call for a Vietnamese university lot, where two-wheelers are the
overwhelming majority. But it is a deliberate change to a documented boundary, not
an oversight, and doc `01` must be amended so the report does not contradict itself
(§11).

**The lot:** 50 motorbike bays + 10 car bays = 60 slots, four gate lanes at two
plazas set back from the lot, one shared entry roadway and one shared exit roadway.

---

## 2. Site layout

Coordinates in metres. Origin at the west end of the central road's south edge;
`+x` east, `+z` north, `+y` up.

### 2.1 Circulation

| Element | Extent | Notes |
|---|---|---|
| Entry plaza | x ∈ [−11, 0], z ∈ [26, 32] | Two lanes: motorbike x ∈ [−11, −6], car x ∈ [−6, 0]. Barriers at z = 29 |
| Shared entry road | x ∈ [−6, 0], z ∈ [6, 26] | Both classes merge here after the barrier |
| Central road | x ∈ [−6, 48], z ∈ [0, 6] | 6 m, one-way west → east. It runs on to x = 48, where it meets the shared exit road along its whole width (amended 2026-09-19, plan 2c-2) |
| Shared exit road | x ∈ [42, 48], z ∈ [6, 26] | |
| Exit plaza | x ∈ [42, 53], z ∈ [26, 32] | Car lane x ∈ [42, 47], motorbike lane x ∈ [47, 53] |
| Traffic lane | (−3, 26) → (−3, 3) → (45, 3) → (45, 26) | The one-way loop's centre line, in driving order: down the entry road, east along the central road, up the exit road. Stored as a `lane` feature whose points are an open path (amended 2026-09-19, plan 2c-2) |

Straight-line distance from a barrier to the nearest bay is ≈ 20 m; the driven path
is ≈ 25 m. The barriers are therefore genuinely remote from the parking area, which
is what the queueing behaviour at a busy gate needs in order to be realistic.

*Amended 2026-10-04 (plan 2c-5): along the one-way lane the driven path from an entry barrier to a finger's aisle is about 39–56 m for a motorbike (M1 and M4 nearest) and about 66 m to the car aisle, not ≈ 25 m; the straight line is ≈ 20 m only from the motorbike barrier to the nearest finger, M4 (doc `01` §2).*

### 2.2 Parking fingers

A **finger** is one aisle with a row of bays on each side. It is the unit that makes
everything else line up:

> **one finger = one aisle = 10 bays = one zone = one camera = one sonar node**

| Finger | Extent | Rows | Bays |
|---|---|---|---|
| M1 | x ∈ [0, 6.9], z ∈ [−5, 0] | west x ∈ [0, 2.2], east x ∈ [4.7, 6.9] | 5 + 5 |
| M2 | x ∈ [8.4, 15.3], z ∈ [−5, 0] | ditto, offset | 5 + 5 |
| M3 | x ∈ [16.8, 23.7], z ∈ [−5, 0] | ditto | 5 + 5 |
| M4 | x ∈ [0, 6.9], z ∈ [6, 11] | north of the central road | 5 + 5 |
| M5 | x ∈ [8.4, 15.3], z ∈ [6, 11] | north of the central road | 5 + 5 |
| Car | x ∈ [26, 42], z ∈ [−12.5, 0] | C1 x ∈ [26, 31], C2 x ∈ [37, 42] | 5 + 5 |

- Motorbike bay **1.0 × 2.2 m**; motorbike aisle **2.5 m**; gap between fingers **1.5 m**.
- Car bay **2.5 × 5.0 m**; car aisle **6.0 m**.
- No row is back-to-back with another. Every bay opens onto an aisle, and every
  aisle opens onto the central road.

**Slot codes:** `M1-01` … `M5-10` (west row 01–05, east row 06–10), `C1-1` … `C2-5`.

Site extent ≈ 64 × 44.5 m.

---

## 3. Sensing

### 3.1 Zone cameras — motorbike fingers are nadir

A 2.5 m aisle puts the camera 2.35 m horizontally from a row's centreline. To see
5 m of row each way from there needs **130° horizontal** — no lens at this price
does that. Oblique placement is arithmetically impossible in a motorbike aisle,
and this is worth stating explicitly in the report because it is the first real
consequence of the smaller bay.

The answer is to look **straight down**:

| | Motorbike | Car |
|---|---|---|
| Pose | nadir, over the aisle centre | oblique, across the aisle (unchanged from `LotLayout.cs`) |
| Height | 4.5 m | 5.5 m |
| Footprint | 9.2 × 5.2 m ⊇ finger 6.9 × 5.0 m | — |
| Slot short side | **139 px** | **138 px** |
| Elevation | 90° (nadir) | **25.0°** |
| Off-frame corners | 0 | 0 |

Both clear doc `04` §3.5's ≥ 80 px floor *and* its ≥ 120 px preference at
**1280×720**. The earlier oblique motorbike layout managed only 99 px and would
have needed 1080p sensors; changing the layout was cheaper than changing the
hardware.

Nadir also removes vehicle-on-vehicle occlusion entirely, which is the degenerate
case doc `04` §3.5's elevation rule exists to avoid. It costs nothing here because
**zone cameras only measure occupancy** — vehicle classification happens at the
gate camera, where the view is oblique and the plate is legible.

Camera positions (aisle centre, finger centre in z):

```
M1 (3.45, 4.5, −2.5)   M2 (11.85, 4.5, −2.5)   M3 (20.25, 4.5, −2.5)
M4 (3.45, 4.5,  8.5)   M5 (11.85, 4.5,  8.5)
C1 camera (36.0, 5.5, −6.25) → looks at (28.5, 0, −6.25)
C2 camera (32.0, 5.5, −6.25) → looks at (39.5, 0, −6.25)
```

### 3.2 Ultrasonic — 60 sensors, and why the cone fits

Sixty sensors, one per bay, overhead at **H = 2.4 m**.

An earlier draft of this design rejected per-bay ultrasonic for motorbikes by
comparing the cone's **floor** footprint (1.29 m at 30°) against the 1.0 m bay. That
comparison is wrong. What decides bleed into the neighbouring bay is the cone
diameter **at the height of the object**, and a motorbike's handlebar is 1.1 m up —
only 1.30 m from the sensor, not 2.40 m:

$$D(1.30) = 2 \times 1.30 \times \tan(15°) = 0.70\ \text{m}$$

| Beam | Handlebar 1.10 m | Saddle 0.78 m | Low scooter 0.55 m |
|---|---|---|---|
| 20° | +0.42 m clear | +0.36 m | +0.32 m |
| **30° (HC-SR04)** | **+0.30 m** | **+0.22 m** | **+0.15 m** |
| 40° | +0.18 m | +0.06 m | **−0.02 m bleed** |
| 60° (JSN-SR04T) | −0.10 m | −0.29 m | −0.42 m |

Worst case — a low scooter pushed hard against the shared boundary — leaves 30°
at exactly **0.00 m** margin, and 40° already bleeding. Two consequences:

- **HC-SR04 (≈30°) is usable per-bay on motorbike slots.** Round-robin already
  guarantees no two sensors fire together, so this is beam geometry only, not
  crosstalk.
- **JSN-SR04T (60°) must be excluded from motorbike bays.** Doc `07` line U2 offers
  it as a waterproof alternative; that offer is now conditional on the bay size.

**Detection margin.** Occupied below H − 0.50 = **1.90 m**. A handlebar reads
1.30 m, a saddle 1.62 m, a rear rack 1.55 m — every case at least **0.28 m** clear
of the threshold. Doc `04` §4.4's threshold needs no change for two-wheelers.

**Mounting point:** 1.0 m behind the bay's front line, over the saddle/handlebar
mass, rather than the car rule of 2.25 m (which on a 2.2 m bay would land behind
the bike).

### 3.3 Node topology — the timing constraint

Doc `04` §4.5's protocol is 5 readings 60 ms apart per sensor, median-of-5. That is
300 ms per sensor:

| Layout | Sweep | 2-of-3 confirm | 30 s DoD |
|---|---|---|---|
| 60 sensors, 1 node | 18.0 s | 54 s | **fails** |
| 30 × 2 nodes | 9.0 s | 27 s | passes, no margin |
| **10 × 6 nodes** | **3.0 s** | **9 s** | **passes** |

Six nodes of ten is also exactly what `SonarNode.cs` already implements
(`10 × 5 × 60 ms = 3 s`), and 10 echo pins + 1 shared trigger = 11 GPIO fits an
ESP32 with no multiplexer. **The node code does not change; only the node count.**

*Amended 2026-10-04 (plan 2c-5): a shared trigger line would fire all ten sensors at once, which the round-robin of doc `04` §4.5 forbids. Each sensor keeps its own trigger pin: 20 GPIO a node, which still fits one ESP32 (doc `07` U4).*

### 3.4 Node registry

Fifteen nodes: 4 gate, 4 zone, 6 sonar, 1 board.

| Kind | Ids |
|---|---|
| gate | `gate-moto-in`, `gate-moto-out`, `gate-car-in`, `gate-car-out` |
| zone | `zone-m-1` (M1,M2), `zone-m-2` (M3,M4), `zone-m-3` (M5), `zone-c-1` (C1,C2) |
| sonar | `sonar-m1` … `sonar-m5`, `sonar-c1` |
| board | `board-1` |

`platform/mosquitto/acl` is written out one device at a time with no wildcard —
deliberately, and correctly, since a wildcard would make FR-7.2's guarantee false
while looking tidy. But fifteen hand-maintained blocks will drift.

**Add `platform/nodes.yaml` as the single source** for the ACL, `MQTT_USERS`, and
the `nodes` seed, with a `--check` mode wired into `.github/workflows/contract.yml`
beside the three existing contract gates. Same philosophy, same enforcement.

---

## 4. Contract changes (`sp_schemas`)

### 4.1 Vehicle class

```python
class VehicleClass(StrEnum):
    MOTORBIKE = "motorbike"
    CAR = "car"
```

Orthogonal to `VehicleType`, which gains five motorbike members
(`scooter`, `underbone`, `manual_moto`, `big_bike`, `electric_moto`) alongside the
seven car types of doc `02` §4.1. A `VEHICLE_TYPE_CLASS` mapping derives the class
from the type, and a validator rejects an inconsistent pair.

Both are published. The class is the reliable one — the **lane** determines it
physically, so it is known even when type classification fails or ANPR returns
nothing at all.

`GateEvent` gains `vehicle_class`. `SlotObservation`, `SensorReading` and
`NodeHealth` are unchanged.

### 4.2 Plate normalisation — a real bug, exposed by motorbikes

Vietnamese motorbike plates carry a **digit inside the series**: `59-F1 234.56`
normalises to `59F123456`. Running that through the current code:

```
59-F1 234.56 → 59F123456 → correct_positional → 59FL23456 → is_valid_plate = True
```

`correct_positional` infers the number of series letters from total length
(`letters = 2 if n == 9 else 1`, `plate.py:78`). A 9-character motorbike plate is
`NN L N NNNNN`; it is read as `NN LL NNNNN`, so the series digit `1` is forced
through `_TO_LETTER` and becomes `L`. **No error is raised and validation still
passes** — the corrupted plate flows on and surfaces later as a false mismatch at
the exit barrier with a rider waiting.

**And it is not a motorbike bug.** The same length assumption breaks an ordinary
car plate with a two-letter series and four digits:

```
51AB-1234 → 51AB1234 → correct_positional → 51A81234 → is_valid_plate = True
```

At length 8 the code assumes one series letter and five digits, so the `B` at
index 3 is force-mapped to `8`. **This has been mangling car plates since the
corrector was written**; the motorbike work only made it visible. Task 1 of the
foundation plan is therefore a fix to shipped behaviour, not preparation for new
behaviour, and it is worth landing on its own regardless of the rest of this
design.

### 4.3 The plate grammar

Every Vietnamese plate in scope, one-line and two-line, reduces to the same string:

```
plate  ::= NN  series  DIGITS
series ::= [A-Z] [A-Z0-9]?          -- 1 or 2 chars; the 2nd may be a letter or a digit
DIGITS ::= \d{4,5}
```

| Printed form | Example | Normalised | Len |
|---|---|---|---|
| `NN-AA` / `NNN.NN` | `51AB-123.45` | `51AB12345` | 9 |
| `NN-A` / `NNN.NN` | `51K-123.45` | `51K12345` | 8 |
| `NN-AA` / `NNNN` | `51AB-1234` | `51AB1234` | 8 |
| `NN-A` / `NNNN` | `51K-1234` | `51K1234` | 7 |
| one line, series letter+digit | `59-F1 234.56` | `59F123456` | 9 |

So `_PLATE_RE` becomes `^(\d{2})([A-Z][A-Z0-9]?)(\d{4,5})$` and lengths 7, 8, 9 are
the only legal ones.

### 4.4 Correction: fix only what every legal parse agrees on

The instinct is to resolve the shape using `vehicle_class`. **That does not work,
and it is worth writing down why**, because the reasoning is what keeps the next
person from reintroducing the bug:

| Length | Parse A | Parse B | Index 3 |
|---|---|---|---|
| 8 | `51 K 12345` (car) | `51 AB 1234` (car) | digit vs letter |
| 9 | `59 F1 23456` (moto) | `59 AB 23456` (moto) | digit vs letter |

Both rows are the *same* vehicle class, so knowing the class settles nothing.
Index 3 is genuinely a free position.

The correct rule is therefore class-independent: **apply the confusion map only at
positions whose character class is identical in every legal parse.**

```
len 7  →  [0,1] digit   [2] letter   [3..6] digit
len 8  →  [0,1] digit   [2] letter   [3] LEAVE   [4..7] digit
len 9  →  [0,1] digit   [2] letter   [3] LEAVE   [4..8] digit
```

`correct_positional` keeps its single-argument signature. No `vehicle_class`
parameter is added anywhere in `plate.py`.

Verified: all five printed forms above survive untouched, while genuine confusions
in the determined positions are still fixed (`5IK12345 → 51K12345`,
`59F1Z3456 → 59F123456`, `29X1234S6 → 29X123456`).

`vehicle_class` remains on `GateEvent` — it drives lane, slot compatibility and
tariff — but it has no role in plate parsing.

---

## 5. Fee model

The current `FeePolicy` is a block-hours model (`free_minutes` + `first_block` +
`additional_block`). It cannot express "2,000 ₫ a visit". Add a mode:

```python
class FeeMode(StrEnum):
    FLAT  = "flat"      # one price for the visit
    BLOCK = "block"     # the existing model, retained

class NightBasis(StrEnum):
    ENTRY = "entry"; EXIT = "exit"; OVERLAP = "overlap"
```

New `FeePolicy` columns: `mode`, `vehicle_class`, `flat_fee`, `night_flat_fee`,
`night_from`, `night_basis`, `curfew_at`, `overtime_block_minutes`,
`overtime_block_fee`, `overnight_fee`. One active policy **per vehicle class**.

### 5.1 The four tiers (motorbike)

1. **Base** 2,000 ₫ per visit.
2. **Night** 3,000 ₫ *instead of* the base, when the session **overlaps** the window
   from 18:00 to end of day.
3. **Overtime** +10,000 ₫ per started hour after the 21:00 curfew, *added* to the
   above.
4. **Overnight** a flat **50,000 ₫**, replacing tiers 1–3 entirely, as soon as the
   session crosses 23:59:59.

| Entry | Exit | Fee | Why |
|---|---|---|---|
| 08:00 | 11:30 | 2,000 | day rate |
| 08:00 | 17:59 | 2,000 | misses the night window |
| 08:00 | 18:01 | 3,000 | overlaps it by one minute |
| 19:00 | 20:00 | 3,000 | night, before curfew |
| 08:00 | 20:59 | 3,000 | just inside curfew |
| 08:00 | 21:01 | 13,000 | one started hour over |
| 20:00 | 23:30 | 33,000 | three started hours over |
| 08:00 | 23:59 | 33,000 | **the most a same-day visit can cost** |
| 08:00 | next day | 50,000 | overnight flat |
| 08:00 | +1 week | 50,000 | overnight flat, duration irrelevant |

Tier 4 is what makes the schedule **bounded**. Without it, per-hour overtime running
freely puts a bike forgotten for a week at **5,813,000 ₫**, and that number would
flow into the revenue report and ruin it.

**The schedule is verified monotone**: over every entry/exit pair at one-minute
resolution, staying longer never costs less. This matters because 50,000 ₫ must
exceed the 33,000 ₫ same-day maximum — if it did not, a driver would be better off
leaving the bike overnight than collecting it at 23:00, and the pricing would work
against the curfew it exists to enforce.

A session crossing midnight also violates the "no overnight parking" policy, so it
is still surfaced to the operator by the existing `sweep_abandoned` path. The fee,
however, is now fully determined and needs no human decision.

**Known sharp edge:** one minute past 21:00 costs the same as fifty-nine. That is
what a per-started-hour penalty means and it is presumably intended as a deterrent,
but if it should be softened, an `overtime_grace_minutes` field is a one-line
addition.

*Amended 2026-10-04 (plan 2c-5): the check that the overnight fee exceeds the most a same-day stay can cost tries two exits for every entry, 23:59:59 and exactly `night_from`, since a same-day fee peaks at one or the other (spec 2026-09-26 §3.2, D4).*

### 5.2 Cars

`mode=FLAT`, `flat_fee=0`, everything else null.

An explicit zero-fee policy, **not** an absent or inactive one. `fee = 0` means
*free by policy*; `fee = NULL` means *could not be computed*. Leaving cars without a
policy would close every car session with a null fee, and the revenue report could
no longer tell a free car from a broken fee calculation.

---

## 6. RFID and the session flow

Both classes are issued cards. All four lanes carry an RFID reader plus a dispenser
(entry) or collector (exit). The card pool is **shared** between classes —
`sessions.vehicle_class` already records the class, and splitting the pool would only
add a place to get it wrong.

Two card kinds:

**Guest** — dispensed at entry, returned at exit. This is the existing anonymous
flow (doc `01` AD-8: session created first, card bound after). Unchanged.

**Registered** — a tag bound permanently to one vehicle, as an HCMUT student card
is. Tapping it identifies the expected plate *before* ANPR runs, which turns ANPR
from identification into **verification**:

| Situation | Action |
|---|---|
| Entry, plate differs from the tag's vehicle | `mismatch_flag`, `needs_review`, **barrier still opens** — doc `01` §6: never let a model's confidence gate a physical barrier |
| Exit, plate differs from the entry plate, or from the tag's vehicle when no entry plate was read | **barrier held**, alert raised. This is the anti-theft case (amended 2026-09-17: see `2026-09-17-sessions-rfid-2b-design.md`, decision B4) |
| Tag already inside an open session | rejected — existing anti-passback |

---

## 7. Database

One Alembic revision.

| Table | Added |
|---|---|
| `slots` | `accepts` (VehicleClass, NOT NULL, default `car`), `map_polygon` (JSONB) |
| `zones` | `accepts`, `map_label` |
| `vehicles` | `vehicle_class`, `owner_name`, `owner_ref` |
| `cards` | `kind` (`guest` \| `registered`), `vehicle_id` (FK, null for guest) |
| `sessions` | `vehicle_class` |
| `fee_policy` | `mode`, `vehicle_class`, `flat_fee`, `night_flat_fee`, `night_from`, `night_basis`, `curfew_at`, `overtime_block_minutes`, `overtime_block_fee` |

`map_polygon` is four `[x, z]` points in **metres, lot-plan coordinates**. It is
deliberately separate from `polygon`, which is normalised 0–1 **camera-image**
coordinates used for `fill_ratio`.

This separation is not tidiness. The existing `LotMap` draws from `polygon`, which
works while one camera covers the whole lot; with seven cameras every zone occupies
the same 0–1 space and the map would draw them all on top of each other.

---

## 8. Lot map

`GET /api/v1/lot-map` returns every slot with `map_polygon`, `state`, `accepts` and
per-source detail, plus zone labels and gate positions from `nodes.config.map_xy`.

A single `LotPlan` component renders it in both places:

- **`/admin`** — full detail; clicking a slot opens its history and any
  camera/ultrasonic disagreement.
- **`/board`** — read-only, beside the counts, with **counts split by class**
  ("còn 12 chỗ xe máy / 3 chỗ ô tô"). No plates and no personal data, so FR-9.7's
  data-minimisation still holds.

`availability.build_snapshot` gains per-class totals. UNKNOWN is still never counted
as free (doc `06` §8.2).

---

## 9. Unity simulation

- **`MotorbikeCatalog`** — five classes at real dimensions (L × W × H, metres):
  scooter 1.87 × 0.68 × 1.10, underbone 1.92 × 0.70 × 1.08, manual 2.00 × 0.72 × 1.09,
  big bike 2.10 × 0.80 × 1.15, electric 1.85 × 0.68 × 1.09. Saddle ≈ 0.78 m,
  handlebar ≈ 1.05–1.10 m. Vietnamese colour distribution reused.
- **`LotLayout`** — rebuilt for the finger geometry, the two plazas and the shared
  roadways, and **generated from `platform/backend/scripts/lot_geometry.py`**, which
  is the single source of every position (amended 2026-09-15; see
  `2026-09-15-lot-map-2a-design.md`, decision D2).
- **`VehicleAgent`** — routes via the shared roadway, the central road and the
  finger aisle. Motorbikes are *pushed* into the bay at walking pace over the last
  2 m, which is what makes the sonar's transient behaviour worth measuring.
- **`GateController`** — four lanes, short (2.0 m) and long (3.5 m) arms; each lane
  reads a card and publishes `vehicle_class`.
- **`SimBridge`** — 15 MQTT connections, each with its own LWT.
- **`VirtualCamera`** — a nadir projection path alongside the existing oblique one.

---

## 10. Testing

| Area | Test |
|---|---|
| Fee | The ten rows of §5.1; the 21:00 boundary at ±1 minute; the 23:59:59 boundary at ±1 second; **a monotonicity property test** sweeping every exit minute and asserting the fee never decreases |
| Plate | All five printed forms of §4.3 survive `correct_positional` unchanged; genuine confusions in the determined positions are still fixed; index 3 is never rewritten at length 8 or 9 |
| Cone geometry | Margin at 30° for each of the three object heights; 60° asserted to bleed |
| Sweep timing | 10 sensors/node ≤ 3.0 s; confirmation ≤ 30 s |
| ACL | `nodes.yaml --check` fails on a hand-edited ACL |
| Availability | Per-class counts; UNKNOWN never free |
| Response models | Every field on the new API models has a default or is required deliberately |

Definition of done additions: a motorbike parks and both sources report it within
30 s; the board shows separate class counts; a registered-tag plate mismatch at exit
holds the barrier; `/admin` renders all 60 bays on the lot plan.

---

## 11. Documentation to amend

| Doc | Change |
|---|---|
| `01` §1 | Move motorbikes into scope; note the date and reason |
| `02` §4.1 | Twelve-class taxonomy; new FRs for the lot map and registered tags |
| `03` §2 | Motorbike plate format; the series-digit rule and the corrector bug |
| `04` §3.5 | Nadir placement for narrow aisles, with the 130° impossibility result |
| `04` §4.4 | Cone diameter measured at object height, not floor |
| `07` | 60 sensors, 6 ESP32 nodes, 7 zone cameras, 4 gate cameras; **U2 JSN-SR04T excluded from motorbike bays**; gate hardware ×4 lanes; one shared inference node rather than one per gate |
| **`08` (new)** | Gate camera and inference placement — the ESP32-versus-SBC question, cost and accuracy across four lanes. Written; see `docs/08-gate-camera-options.md` |

*Amended 2026-10-04 (plan 2c-5): done. Plan 2c-5 made every amendment this table lists for docs `01`–`04` and `07` (spec 2026-10-04 §3–§8); doc `08` was already written.*

---

## 12. Out of scope

Unchanged from doc `01`: payment collection, multi-storey, multi-lot federation,
foreign/military plates. Also excluded here: overnight parking (policy forbids it;
the fee engine flags rather than prices it), and per-class card pools.

Doc `05` §7's limits still stand in full. This simulation validates platform
correctness, dashboard behaviour, filtering robustness, camera placement and
scalability — **not** ANPR accuracy, ultrasonic accuracy, or real-world latency.
A raycast models geometry, not acoustics.
