# The simulated lot

Everything here is generated from the platform's sources by `sim/unity/tools/generate_lot_data.py`:
change the source and regenerate; never edit `LotData.generated.cs`.

## Coordinates

The lot plan's (x, z) in metres is Unity's world (x, 0, z), with +y up: +x east, +z north, the
origin at the west end of the central road's south edge (`lot_geometry.py`). `LotMath.ToWorld` is the
one conversion.

## The lot

| Part | Where (plan metres) |
|---|---|
| Motorbike fingers M1, M2, M3 | x 0–6.9, 8.4–15.3, 16.8–23.7; z −5 to 0 |
| Motorbike fingers M4, M5 | x 0–6.9, 8.4–15.3; z 6 to 11 |
| One finger | a west row of five 1.0 × 2.2 m bays (01–05), a 2.5 m aisle, an east row (06–10) |
| Car rows C1, C2 | x 26–31 and 37–42, z −12.5 to 0; five 2.5 × 5.0 m bays each; the car aisle x 31–37 |
| Central road | x −6 to 48, z 0 to 6; driven west to east on z = 3 |
| Entry road, exit road | x −6 to 0 and 42 to 48; z 6 to 26 |
| Entry plaza, exit plaza | x −11 to 0 and 42 to 53; z 26 to 32; the barriers on z = 29 |
| Lanes | motorbike in x −11 to −6, car in −6 to 0, car out 42 to 47, motorbike out 47 to 53 |

Only the ground has a collider among the lot's parts: an empty bay's echo is the floor, at 2.40 m.

## The cameras

| Zone | Node | Camera | Pose |
|---|---|---|---|
| 1, M1 | zone-m-1 | nadir | (3.45, 4.5, −2.5), the image's top to the north |
| 2, M2 | zone-m-1 | nadir | (11.85, 4.5, −2.5) |
| 3, M3 | zone-m-2 | nadir | (20.25, 4.5, −2.5) |
| 4, M4 | zone-m-2 | nadir | (3.45, 4.5, 8.5) |
| 5, M5 | zone-m-3 | nadir | (11.85, 4.5, 8.5) |
| 6, C1 | zone-c-1 | oblique | (36.0, 5.5, −6.25), looking at (28.5, 0, −6.25) |
| 7, C2 | zone-c-1 | oblique | (32.0, 5.5, −6.25), looking at (39.5, 0, −6.25) |

All render 1280 × 720 with a 60° vertical field of view (`sensor_geometry.py`, whose tests hold them
to doc `04` §3.5: every bay wholly in frame, a bay's short side at least 138 px, the car rows seen at
25° or steeper). A camera's pole stands clear of every aisle and out of its view.

## The sonars

One per bay, 2.4 m up over the bay's middle along the row, 1.0 m (motorbike) or 2.25 m (car) behind
its front line, the edge on the aisle. Nodes `sonar-m1` to `sonar-m5` take one finger each, index 0–9
in bay order; `sonar-c1` takes C1 (0–4) and C2 (5–9). Each is a box of its own (doc `05` §4); the ten of a
node share its login, as they do behind the real bridge.

## Vehicles

| Class | Type | L × W × H (m) |
|---|---|---|
| Motorbike | scooter | 1.87 × 0.68 × 1.10 |
| Motorbike | underbone | 1.92 × 0.70 × 1.08 |
| Motorbike | manual_moto | 2.00 × 0.72 × 1.09 |
| Motorbike | big_bike | 2.10 × 0.80 × 1.15 |
| Motorbike | electric_moto | 1.85 × 0.68 × 1.09 |
| Car | sedan | 4.60 × 1.80 × 1.45 |
| Car | hatchback | 4.00 × 1.75 × 1.50 |
| Car | suv_crossover | 4.70 × 1.90 × 1.75 |
| Car | van_minibus (minivan) | 4.90 × 1.90 × 1.80 |
| Car | pickup | 5.37 × 1.92 × 1.88 |
| Car | other | 3.80–4.80 × 1.70–1.90 × 1.45–1.85, drawn per vehicle |

Car bays are one size, for light vehicles only; no truck is simulated. A motorbike's saddle is at
0.78 m and its handlebar at its full height. A parked vehicle's far end is 0.05 m inside the bay's
back line; a pickup overhangs the front line by about 0.4 m.

## Paths

A vehicle's centre follows waypoints (`Paths.cs`); it faces along its way, or against it while backing.
1. **Approach**: from 12 m north of its entry barrier, south to the stop line, its front 0.5 m short of
   the barrier. Vehicles queue there with a 2 m gap (1 m between motorbikes).
2. **In**: through the barrier, down the entry road (x = −3), east along the central road (z = 3), into
   its aisle, nose first into its bay; a motorbike is pushed the last 2 m at 1.2 m/s.
3. **Out**: backing out to the aisle, out to the central road, east to the loop's corner (45, 3).
4. **Exit**: up the exit road to its class's exit stop line, queued as at the entry.
5. **Depart**: through the exit barrier and 12 m north, where it is removed. A vehicle refused at the
   entry turns round and leaves the same way; one held at the exit and not released in three minutes is
   removed.

Speeds: a car 4 m/s on the roads and 1.5 m/s in an aisle; a motorbike 3.5 and 1.5 m/s.

## Layers

`SplVehicle` (8) holds vehicles; the cameras' masks see only these, and only their zone's class.
`SplObstacle` (9) holds the bins, which the sonar hears and the cameras do not.
