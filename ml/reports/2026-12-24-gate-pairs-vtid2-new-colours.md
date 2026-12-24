# The vehicle check at the exits, on pairs of photos that are not gate photos

- Date: 2026-12-24
- Commit: e4e2cbd
- Test sets:
  - Vehicle Type Image Dataset (Version 2): VTID2, version 3, by N. Boonsirisumpun and O. Surinta (Mendeley Data, doi:10.17632/htsngg9tpc.3), https://data.mendeley.com/datasets/htsngg9tpc; licence: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); 130 cars, 260 photos, 16900 pairs

## Read this first

The photos: Vehicle Type Image Dataset (Version 2): VTID2, version 3, by N. Boonsirisumpun and O. Surinta (Mendeley Data, doi:10.17632/htsngg9tpc.3), https://data.mendeley.com/datasets/htsngg9tpc.

**These are not gate photos. The figures show that the tool works and roughly how the rules behave; they decide nothing at a gate.**

What they do show is how the check treats two different vehicles:

- Cars, 16770 pairs of different vehicles: 35.4 % held, 45.0 % warned, 18.0 % passed, 1.5 % not compared.

Do not read the figures for the same vehicle as a rate of false holds. They are only as good as the way these pairs were found: two photos of one folder whose perceptual hashes are 1 to 4 bits apart; the pairs that VTID2 version 3 gives with all its photos readable were looked at by eye, and those showing two cars, or a car already listed, are left out by name; most pairs are one camera frame saved twice, so the same vehicle looks far more alike than at a gate, and the plates are blurred.

## What the barrier would do

Each pair is an entry photo and an exit photo. It is judged as if the plate had been read on both and matched, so only the look of the vehicles decides. **Held**: the barrier stays closed until a guard answers. **Warned**: it opens and the guard is told. **Passed**: it opens. **Not compared**: no vehicle was chosen in one of the photos. This check then lets the vehicle out, but the plate check usually holds it: a gate does not accept a plate that is on no vehicle.

Each cell is a count, its share and the 95 % Wilson interval.

Settings, as the platform ships them: `appearance_low` 0.7, `appearance_high` 0.9, `color_read` 0.35, `type_read` 0.85, `motorbike_similarity_hold` off.

### Cars

| Pairs of | n | Held | Warned | Passed | Not compared |
|---|---:|---:|---:|---:|---:|
| the same vehicle | 130 | 0 (0.0 %; 0.0-2.9 %) | 7 (5.4 %; 2.6-10.7 %) | 122 (93.8 %; 88.3-96.8 %) | 1 (0.8 %; 0.1-4.2 %) |
| different vehicles | 16770 | 5940 (35.4 %; 34.7-36.1 %) | 7547 (45.0 %; 44.3-45.8 %) | 3025 (18.0 %; 17.5-18.6 %) | 258 (1.5 %; 1.4-1.7 %) |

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
| 0.50 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 916 (19.0 %; 17.9-20.1 %) |
| 0.55 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 923 (19.1 %; 18.0-20.2 %) |
| 0.60 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 995 (20.6 %; 19.5-21.8 %) |
| 0.65 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1312 (27.2 %; 25.9-28.4 %) |
| 0.70 (shipped) | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 1896 (39.3 %; 37.9-40.6 %) |
| 0.75 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 2470 (51.1 %; 49.7-52.5 %) |
| 0.80 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 2784 (57.6 %; 56.2-59.0 %) |
| 0.85 | 70 | 0 (0.0 %; 0.0-5.2 %) | 4830 | 2924 (60.5 %; 59.2-61.9 %) |

The false holds are of the same pairs as in the tables above, so the warning there holds here too: do not read them as a rate of false holds.

## May the check hold?

These are not gate photos, so they decide nothing. The settings stay as they are.

## Limits

- Pairs of different vehicles share their photos, so they are not independent, and their intervals are narrower than they should be.
- Every photo could be opened.
- The body-type model was trained on part of these photos, so its body types are better here than at a gate.
- The recognizer gives another colour for about one in five of such cars, as the check counts colours (ml/reports/2026-12-24-colour-roi.md). A misread colour can make two different cars look alike, and two alike look different, so it works both ways.
- 17 cars were left out because the list already had them. They were found by eye, among the pairs that the check's own image comparison ranked as most alike. So a few different cars that look alike may have gone with them, which makes the check look better, and a few cars may still be in the list twice, which makes it look worse.
- The plates are blurred, so these photos say nothing about reading plates.
