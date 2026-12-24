# Vehicle colour: the band that is read, before and after

- Date: 2026-12-24
- Code: `platform/recognizer/spl_recognizer/colour.py`; "before" is commit f0519be, "after" is the commit that adds this report
- Photos: VTID2 version 3 (https://data.mendeley.com/datasets/htsngg9tpc, CC BY 4.0) and Stanford Cars, the public sets `ml/README.md` describes
- The labels and the list of photos are under `ml/data/colour_labels/`, not in git

**These are not gate photos.** They show that the fix works and which way it moves; they do not say how often a gate reads a
colour right.

## The fault

104 of 257 cars of VTID2 (the photos of the gate-pair list) read as blue. For a front or a rear view the colour was read from 15 to
45 %, or 10 to 35 %, of the height of the vehicle's box. That is the windscreen or the rear window. The glass shows the sky, it was the
largest cluster, and so it named the car.

Proof by one change: with only these two bands moved to 45 to 70 % and nothing else touched, the cars that wrongly read as blue went from
24 to 1 of 60 front views and from 9 to 0 of 45 rear views. The side views, whose band did not move, kept their 7 of 50.

Moving the band uncovered a second fault. Pixels brighter than L* 95 were dropped as glare, but white paint in the sun is that bright
too (17 to 34 % of the band on many white cars), so the dark grille won. The same rule dropped the paint of a very black car as shadow.
Pixels beyond a limit now stay when they are more than 15 % of the region.

## How it was measured

Cars were drawn at random per view (as the recognizer names it) and labelled by eye, by Claude, without seeing the recognizer's answer.
Where two names were possible (silver or grey, for example) both count as right; photos on which the eye cannot decide were left out. No two photos
are within 10 bits of each other's perceptual hash. 304 cars were used to choose the bands and the 15 %. The 135 cars of the second
set were drawn and labelled after the code was fixed, and measured once.

**Right**: the name is a labelled one. **Fits**: right, or a neighbour that the gates accept as the same colour (white and silver, silver and grey, grey and
black). In brackets: 95 % Wilson intervals.

## The 135 cars not used for any choice

| View | n | Right before | Right after | Fits before | Fits after | Wrongly blue |
|---|---:|---|---|---|---|---:|
| Front | 57 | 17 (30 %; 20-43 %) | 27 (47 %; 35-60 %) | 23 (40 %; 29-53 %) | 43 (75 %; 63-85 %) | 25 → 0 |
| Rear | 47 | 14 (30 %; 19-44 %) | 24 (51 %; 37-65 %) | 22 (47 %; 33-61 %) | 38 (81 %; 67-90 %) | 13 → 2 |
| Side | 31 | 18 (58 %; 41-74 %) | 20 (65 %; 47-79 %) | 30 (97 %; 84-99 %) | 31 (100 %; 89-100 %) | 1 → 0 |
| All | 135 | 49 (36 %; 29-45 %) | 71 (53 %; 44-61 %) | 75 (56 %; 47-64 %) | 112 (83 %; 76-88 %) | 39 → 2 |

## All 439 labelled cars

| View | n | Right before | Right after | Fits before | Fits after | Wrongly blue |
|---|---:|---|---|---|---|---:|
| Front | 176 | 55 (31 %) | 90 (51 %) | 82 (47 %) | 132 (75 %) | 64 → 2 |
| Rear | 126 | 37 (29 %) | 73 (58 %) | 60 (48 %) | 104 (83 %) | 31 → 3 |
| Side | 129 | 78 (60 %) | 81 (63 %) | 113 (88 %) | 114 (88 %) | 12 → 10 |
| Unknown | 8 | 4 | 4 | 7 | 7 | 0 → 0 |
| All | 439 | 174 (40 %) | 248 (56 %) | 262 (60 %) | 357 (81 %) | 107 → 15 |

By true colour, right before → after: white 25 → 40 of 113, black 28 → 78 of 84, silver 40 → 36 of 95, grey 19 → 20 of 37, red 28 → 34 of 49,
blue 26 → 25 of 30, brown or beige 2 → 6 of 17, green 3 → 4 of 8, orange 1 → 3 of 3, yellow 2 → 2 of 3.

Silver is the one that lost: it is now called grey more often, which the gates accept.

## What it does to the comparison at the gates

Two of the labelled cars, one seen from the front and one from the rear, as at an entry and an exit (the 135 cars; pairs share photos, so
no interval is given):

| | Before | After |
|---|---:|---:|
| Same true colour, but read as different | 210 of 334 (63 %) | 87 of 334 (26 %) |
| Truly different colours, and read as different | 626 of 965 (65 %) | 613 of 965 (64 %) |

Before, the colour said "different" as often for the same colour as for another one.

With the platform's own `compare_vehicles` and its shipped settings on the pairs of `ml/data/gate_pairs/vtid2.csv` (257 of 260 photos have a vehicle):

| | Held | Warned | Passed | Not compared |
|---|---:|---:|---:|---:|
| Same car, 130 pairs, before | 0 | 2 | 126 | 2 |
| Same car, after | 0 | 6 | 122 | 2 |
| Different cars, 16,770 pairs, before | 6,023 (35.9 %) | 7,970 (47.5 %) | 2,391 (14.3 %) | 386 |
| Different cars, after | 5,699 (34.0 %) | 7,475 (44.6 %) | 3,210 (19.1 %) | 386 |

Different cars pass more often because cars of one colour no longer look different by chance. The warnings on the same car went up: seen at an angle, a car's
lit and shaded sides are almost equally large in the band, and either can win.

The tool `ml/spl_ml/eval/gate_pairs.py` encodes each photo again first, as a gate does, so its figures differ a little: different cars held
37.3 → 35.4 %, warned 47.8 → 45.0 %, passed 13.4 → 18.0 %; the same car warned 5 → 7 of 130, held 0 → 0. Its reports are
`2026-12-24-gate-pairs-vtid2.md` (before) and `2026-12-24-gate-pairs-vtid2-new-colours.md` (after). With the old colour rules in place
of the new ones, today's code gives the earlier report's figures exactly, so the colour alone makes the difference.

## Thresholds this moves

None was changed. `color_read` (0.35) and `color_high` (0.60) are compared with the share of the winning cluster, and that share fell:
its median went from 0.59 to 0.53 on the 257 photos. The share of reads at or above `color_high` went from 47.5 % to 26.5 %, so fewer colours show as "high". The level now
means something: at or above 0.60, 118 of 129 reads fit (91 %), before 76 of 138 (55 %). Hardly any read is below `color_read`, before or after.

## What is left

- White is still called silver or grey more often than white, and 9 of the 10 side views that wrongly read as blue are white cars with a bluish cast. Both come from the
  naming limits of doc 03 section 5, step 5, which wait for labelled photos of the lot's own cameras.
- Motorbikes: their band did not move, but the 15 % rule holds for them too. Of 31 labelled ones 29 read the same as before; right 22 → 23, fits 25 → 25.
- One person's eye is one opinion. The same photos labelled by somebody else would move the figures a little.
