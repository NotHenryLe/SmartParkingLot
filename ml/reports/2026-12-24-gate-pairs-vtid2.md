# The vehicle check at the exits, on pairs of photos that are not gate photos

- Date: 2026-12-24
- Commit: d39695a
- Test sets:
  - Vehicle Type Image Dataset (Version 2): VTID2, version 3, by N. Boonsirisumpun and O. Surinta (Mendeley Data, doi:10.17632/htsngg9tpc.3), https://data.mendeley.com/datasets/htsngg9tpc; licence: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); 130 cars, 260 photos, 16900 pairs

## Read this first

**Measured before the colour fix of the same day. The figures of today's code are in `2026-12-24-gate-pairs-vtid2-new-colours.md`.**

The photos: Vehicle Type Image Dataset (Version 2): VTID2, version 3, by N. Boonsirisumpun and O. Surinta (Mendeley Data, doi:10.17632/htsngg9tpc.3), https://data.mendeley.com/datasets/htsngg9tpc.

**These are not gate photos. The figures show that the tool works and roughly how the rules behave; they decide nothing at a gate.**

What they do show is how the check treats two different vehicles:

- Cars, 16770 pairs of different vehicles: 37.3 % held, 47.8 % warned, 13.4 % passed, 1.5 % not compared.

Do not read the figures for the same vehicle as a rate of false holds. They are only as good as the way these pairs were found: two photos of one folder whose perceptual hashes are 1 to 4 bits apart; the pairs that VTID2 version 3 gives with all its photos readable were looked at by eye, and those showing two cars, or a car already listed, are left out by name; most pairs are one camera frame saved twice, so the same vehicle looks far more alike than at a gate, and the plates are blurred.

## What the barrier would do

Each pair is an entry photo and an exit photo. It is judged as if the plate had been read on both and matched, so only the look of the vehicles decides. **Held**: the barrier stays closed until a guard answers. **Warned**: it opens and the guard is told. **Passed**: it opens. **Not compared**: no vehicle was chosen in one of the photos. This check then lets the vehicle out, but the plate check usually holds it: a gate does not accept a plate that is on no vehicle.

Each cell is a count, its share and the 95 % Wilson interval.

Settings, as the platform ships them: `appearance_low` 0.7, `appearance_high` 0.9, `color_read` 0.35, `type_read` 0.85, `motorbike_similarity_hold` off.

### Cars

| Pairs of | n | Held | Warned | Passed | Not compared |
|---|---:|---:|---:|---:|---:|
| the same vehicle | 130 | 0 (0.0 %; 0.0-2.9 %) | 5 (3.8 %; 1.7-8.7 %) | 124 (95.4 %; 90.3-97.9 %) | 1 (0.8 %; 0.1-4.2 %) |
| different vehicles | 16770 | 6259 (37.3 %; 36.6-38.1 %) | 8012 (47.8 %; 47.0-48.5 %) | 2241 (13.4 %; 12.9-13.9 %) | 258 (1.5 %; 1.4-1.7 %) |

Do not read the figures for the same vehicle as a rate of false holds. They are only as good as the way these pairs were found: two photos of one folder whose perceptual hashes are 1 to 4 bits apart; the pairs that VTID2 version 3 gives with all its photos readable were looked at by eye, and those showing two cars, or a car already listed, are left out by name; most pairs are one camera frame saved twice, so the same vehicle looks far more alike than at a gate, and the plates are blurred.

## A plate without a vehicle

A gate does not accept a readable plate when no vehicle of its class is found around it. When the vehicle is there and the detector missed it, an honest driver is held. A photo with two different numbers is not counted: a gate reads neither.

Settings, as the platform ships them: `require_plate_on_vehicle` on, `plate_read` 0.7, `plate_width_fail_px` 60, `sharpness_fail` 300, `dark_fail` 0.25, `overexposed_fail` 0.6, `tilt_fail_deg` 20, `tilt_fail_deg_double` 15.

| Class | Photos | With a readable plate | Of these, no vehicle around it |
|---|---:|---:|---:|
| Cars | 260 | 0 | not enough photos |

## Other values of `appearance_low`

A higher value holds more vehicles, right and wrong ones. The table is from one half of the vehicles; pairs across the two halves are left out, and so are pairs that were not compared. **False holds** are of the same vehicle, **catches** of two different ones.

No value is chosen here: the best value for photos that are not from a gate need not be the best one at a gate.

### Cars

| `appearance_low` | Same vehicle | False holds | Different vehicles | Catches |
|---|---:|---:|---:|---:|
| 0.50 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1010 (20.9 %; 19.8-22.1 %) |
| 0.55 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1017 (21.1 %; 19.9-22.2 %) |
| 0.60 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1079 (22.3 %; 21.2-23.5 %) |
| 0.65 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1349 (27.9 %; 26.7-29.2 %) |
| 0.70 (shipped) | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1922 (39.8 %; 38.4-41.2 %) |
| 0.75 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 2481 (51.4 %; 50.0-52.8 %) |
| 0.80 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 2792 (57.8 %; 56.4-59.2 %) |
| 0.85 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 2927 (60.6 %; 59.2-62.0 %) |

The false holds are of the same pairs as in the tables above, so the warning there holds here too: do not read them as a rate of false holds.

## May the check hold?

These are not gate photos, so they decide nothing. The settings stay as they are.

## Limits

- Pairs of different vehicles share their photos, so they are not independent, and their intervals are narrower than they should be.
- Every photo could be opened.
- The body-type model was trained on part of these photos, so its body types are better here than at a gate.
- The recognizer misreads the colour of many of these cars: many come out blue that are not. Different cars then look alike in colour, which makes the check look worse.
- 17 cars were left out because the list already had them. They were found by eye, among the pairs that the check's own image comparison ranked as most alike. So a few different cars that look alike may have gone with them, which makes the check look better, and a few cars may still be in the list twice, which makes it look worse.
- The plates are blurred, so these photos say nothing about reading plates.
