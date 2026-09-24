# Plan 2c-2: the lot-plan redesign (design)

**Date:** 2026-09-19
**Parent spec:** `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` (the lot, §2).
**Builds on:** `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` (the lot plan on the web).
**Status:** implemented on branch `lot-plan-2c2` (plan `docs/superpowers/plans/2026-09-23-lot-plan-redesign-2c2.md`), and accepted on the live dev stack on 2026-09-24.

---

## 1. Goal and scope

On 2026-09-17, after the plan 2a cutover, the user found the lot plan "not quite friendly" and
asked for four changes:
- the roads should visibly connect
- the roads should carry dashed lines
- zone labels should not sit on the roads
- the slot drawer should be larger

The 2a final review added two board gaps: the FULL state fails doc 06's 7:1 contrast rule, and the
gate labels are Vietnamese only. This plan delivers all six, plus the deferred fixes that live in
the same files.

Plan 2c is a series of specs. **2c-1** (CI and the test harness) runs in parallel in another session.
This is **2c-2**. The scope is **targeted fixes**: the map keeps today's look and interaction, and a
palette refresh, zoom/pan and filters are out of scope (§10).

### Decisions taken in brainstorming

| # | Decision |
|---|---|
| D1 | **Targeted fixes.** Keep today's look; fix what was asked, plus the deferred items in the same files. |
| D2 | **The roads join.** The central road runs to x = 48, where it meets the shared exit road. |
| D3 | **Markings:** a dashed centre line, plus direction arrows in each lane (mockup option B). |
| D4 | **The markings come from a lane path in the geometry.** `lot_geometry.py` defines one `lane` feature, the loop's centre line in driving order. The frontend draws from it, and Unity (plan 3) can reuse it. |
| D5 | **Zone labels sit at their zone's outer end**, the side away from the nearest road. M1–M3, C1 and C2 move below their bays; M4 and M5 stay above theirs. |
| D6 | **Slot drawer:** 896 px (`max-w-4xl`), two columns: sensors on the left, events on the right at full height. |
| D7 | **Gate captions:** "Vào" over "In" (or "Ra" over "Out"), with the vehicle class shown as a car or motorbike pictogram in the lane. |
| D8 | **FULL red is `#991B1B`** (8.3:1), and the board's secondary text also rises to at least 7:1. |
| D9 | **Rollout:** a new `seed --site-only` rewrites only the lot geometry in the live database. |

The mockups behind D3–D8 were drawn to scale from `lot_geometry.py`. They are in the brainstorm
workspace, which is git-ignored and not part of this spec.

---

## 2. Geometry and contract

### 2.1 `platform/backend/scripts/lot_geometry.py`

- **Central road:** `_rect(-6.0, 48.0, 0.0, 6.0)` (was `42.0`). It now shares an edge with the
  shared exit road (x ∈ [42, 48], z = 6), so the corner x ∈ [42, 48], z ∈ [0, 6] is road. The site
  bounds do not change, because x = 48 is already inside them.
- **The lane path.** `FEATURES` gains one feature after the roads:
  `FeatureSpec(LotFeatureKind.LANE, "Traffic lane", [[-3, 26], [-3, 3], [45, 3], [45, 26]])`. That is
  the centre line of the one-way loop in **driving order**:
  1. down the shared entry road (x = −3)
  2. east along the central road (z = 3)
  3. up the shared exit road (x = 45)

  It starts and ends on a plaza's edge (z = 26). The points are rounded with `_r` like every other
  coordinate. They are **derived** from the three roads' centre lines, as the aisles are derived
  from the zones, so the lane cannot drift from its roads. (Clarified with the implementation
  plan.)
- The feature order becomes: plazas, roads, lane, aisles.

### 2.2 Contract (`sp_schemas`)

- `LotFeatureKind` gains `LANE = "lane"`.
- `LotFeature` is unchanged. Its docstring gains one sentence: for `kind == "lane"`, `polygon` holds
  an **open path in driving order**, not a closed area.
- There are no new fields and no migration:
  - `lot_features.kind` is a `VARCHAR` with no CHECK constraint (`enum_column`, non-native since
    0003).
  - `polygon` is already a list of points with no minimum length.
- `platform/frontend/src/types/api.d.ts` is regenerated, and the hand-kept `lib/types.ts` is edited
  to match (it mirrors `LotFeatureKind`).
- `test_public_minimisation.py` needs no change: `LotFeature`'s fields stay the same.

### 2.3 Gate captions come from public data

`LotPlanGate` already carries `direction` and `accepts` (FR-9.7-safe), so the bilingual captions
and pictograms (§3.4) need no contract change.

`nodes.config.map_label` ("Vào · xe máy" and so on) stays in the payload. It becomes the gate's
tooltip, and the fallback caption for a gate missing `direction` or `accepts`.

### 2.4 Seed (`platform/backend/scripts/seed.py`)

- `seed_site` already deletes and rewrites `lot_features`, so the new road and the lane arrive
  through it unchanged.
- New flag **`--site-only`**: it runs `seed_site` alone, commits, and exits.
- The plain seed runs lot, site, fee policies and fleet in one transaction. It is therefore unsafe
  for this rollout:
  - a known defect in `seed_fleet` (2b follow-ups, T7) can abort the run and roll back the
    geometry with it;
  - a re-run can re-apply fee policies over an operator's edits.

  `--site-only` touches only `lot_features` and the gates' `nodes.config` keys, which it merges as
  today.

---

## 3. The map component (`platform/frontend/src/components/lot-plan.tsx`)

The component still holds no coordinate of its own: every position is derived from the payload.

Metre constants for drawing (dash lengths, offsets, sizes) are allowed, as today's barrier arm and
label sizes are.

### 3.1 Layers, bottom to top

1. area features: plazas, roads, aisles
2. lane markings (§3.2)
3. bays
4. gates: barrier, caption, pictogram (§3.4)
5. zone labels (§3.3)

- **Seams.** Plazas and roads are drawn with a 0.06 m stroke in their own fill colour, so shared
  edges show no hairline seams (anti-aliasing between separate polygons).
- **Unknown kinds.** A feature whose `kind` the component does not know is **skipped**. Today it
  would be filled with `undefined`, which SVG draws as black. Skipping it makes backend-first and
  frontend-first deploys equally safe.

### 3.2 Lane markings

For each `lane` feature:

- **Centre line.** A polyline along the path. Dash 1.6 m, gap 1.4 m, width 0.18 m, round joins.
- **Arrows.** Chevrons pointing in driving order, one in each lane, 1.5 m either side of the centre
  line. They are spaced about every 8 m along each segment, and none sits within 3 m of a corner.
  Chevron size 1.4 m, stroke 0.3 m.
- **Colours.**

  | Theme | Line | Arrows |
  |---|---|---|
  | Dark (the board) | `#CBD5E1` (9.9:1 on the road `#1F2937`) | `#94A3B8` (5.7:1) |
  | Light (`/admin`) | `#64748B` (3.9:1 on the road `#E2E8F0`) | `#64748B` |

  `#94A3B8` would be 2.1:1 on the light road, so `/admin` does not use it.

### 3.3 Zone labels at the outer end

- **The rule.** For each zone, take the bounding box of its bays. Find the gap to the nearest road
  feature above it and the nearest one below it. Only roads that overlap the box's x-range count; a
  shared boundary point is not overlap.
  - The label goes on the side **farther** from a road.
  - A zone with no road on either side, or a tie, keeps today's placement: above.
- **The result on today's lot:**
  - M1, M2, M3, C1 and C2 each have the central road directly above them (gap 0), so their labels go
    **below** their bays.
  - M4 and M5 have it directly below them, so their labels stay **above**.
- **Placement.** The label clears the bays by `LABEL_CLEAR_M`, just as today's top placement does.
  On the board it is two lines (finger over free count), and on `/admin` one line
  (`M1 · 4/10`).
- **The drawing grows at the bottom.** A new `extraBottom` mirrors `extraTop`. The `viewBox` grows
  downward until the lowest label, plus `LABEL_CLEAR_M`, fits inside it. As with the gate labels
  at the top, a label may use the margin.
  - On the board, at `labelScale` 2.4, that is 4.64 m.
  - On `/admin` it is 0.26 m.

  (Clarified with the implementation plan. The first estimates here, about 6.1 m and 1.8 m, came
  from the brainstorm mockups, which kept a full margin below the labels.)
- The zone-label comment at `lot-plan.tsx:169-170` ("on the central road … on purpose") and the
  `PLAN_LABEL_SCALE` comment in `app/board/page.tsx` ("a finger's two-line label would outgrow the
  6 m central road it stands on") are rewritten to match.

### 3.4 Gate captions and pictograms

- **Captions** come from `direction`: entry → "Vào" / "In", exit → "Ra" / "Out".
  - **Board:** two lines, Vietnamese over English, through the existing `stackedLines` and
    `gateLabelBaselines`. Both lines are short, so the crowded-pair rule still raises one label of
    each plaza pair, and the label height does not change.
  - **`/admin`:** one line, "Vào · In".
- **Pictograms** come from `accepts`: a side-view car or motorbike, 2.6 m wide, stroked in the gate
  colour.
  - It stands in the gate's lane on the **lot side** of its barrier, centred 1.55 m from the
    barrier line, between the barrier and the plaza's edge.
  - It is a map marking, not text, so the 32 px text rule does not apply to it.
- **Fallback.** A gate missing `direction` or `accepts` shows its `label` as today, with no
  pictogram.
- The gate's `label` becomes the gate group's `<title>` tooltip.
- Gate groups are keyed by index, not by label. Two gates may share a label.

### 3.5 Keyboard and screen readers (`/admin` only)

When `onSelect` is given:

- the SVG is `role="group"` with `aria-label="Parking lot plan"`
- each bay is `role="button"`, `tabIndex={0}`, with `aria-label` "M2-07, occupied" (its code and
  shown state)
- Enter and Space call `onSelect`
- a visible focus outline appears: a 0.22 m sky-blue (`#0EA5E9`) stroke. It is deliberately not the
  amber already used to outline bays whose two sources disagree.

Without `onSelect` (the board), nothing is focusable and the SVG stays `role="img"`. That is doc 06
§8.2's kiosk rule: no focusable elements.

---

## 4. The board (`platform/frontend/src/app/board/page.tsx`)

- **FULL red:** `#991B1B`. Set it in `tailwind.config.ts` (`board.full`) and in both inline
  `#EF4444` uses: the class panel and the whole-lot viewport.
- **Secondary text on the dark ground:**

  | Text | Today | New | Contrast |
  |---|---|---|---|
  | "/ 50" totals | white/45 | **white/70** | 9.6:1 on the ground, 8.7:1 on a panel |
  | Footer | white/55 | **white/70** | 9.6:1 |
  | Stale/unknown grey (`board.muted`, and the inline count colour) | `#64748B` | **`#A1ADC0`** | 7.7:1 on a class panel, 8.5:1 on the ground (corrected in the final review: `#94A3B8` was 7.5:1 on the ground but 6.8:1 on the panel the count stands on) |

- **On the red:** labels, count and totals are **full white** (8.3:1). white/90 would be only
  6.96:1. When the whole lot is full, the header and the footer stand on the red as well, so the
  clock, "· SMART PARKING" and the update line turn full white too. (Clarified with the
  implementation plan: 70% white on `#991B1B` is only 4.75:1.)
- **Portrait header.** "· SMART PARKING" gets `whitespace-nowrap`. On 1080×1920 it then moves to
  the header's second line as a whole, instead of breaking inside the phrase.
- **Sizes after the change** (to be re-measured in acceptance, §6):

  | Kiosk | Map scale | Gate labels | Zone labels |
  |---|---|---|---|
  | 1920×1080 | about 16.1 px/m, now height-limited | about 35 px (was 38) | about 43 px |
  | 1080×1920 | 15.15 px/m, unchanged | 32.7 px | 40 px |

  Everything stays above doc 06's 32 px floor.

---

## 5. `/admin` (`platform/frontend/src/app/admin/page.tsx`, `lib/api.ts`)

### 5.1 The slot drawer

- `SlotSheet` passes `width="max-w-4xl"` (896 px) to `Sheet`. The other drawers keep the
  `max-w-2xl` default.
- **Layout.**
  - **At `md` and wider:** two columns. The left one is 320 px and holds the class, the camera and
    ultrasonic cards, and the source note. The right one holds "Recent events, both sources",
    which fills the drawer's height and scrolls on its own. The `max-h-96` cap goes.
  - **Below `md`:** one column.
- The drawer shows the same data as today, 60 events.

### 5.2 Coalesced refetches (2a follow-up M6)

- **Today.** Every `slot_state`, `node_health` or `gate_status` event invalidates `["slots"]`,
  `["lot-map"]`, `["nodes"]` and `["gates"]` at once. That is over 120 full `/api/v1/lot-map`
  fetches a minute per admin tab.
- **New.** Such events set a pending flag instead. A timer invalidates the same four queries at
  most once a second: one second after the first event of a burst. The timer is cleared on unmount.
- **Cancellation.** `api.get` gains an optional `AbortSignal` (`get: <T>(path, signal?)`), and
  these queries pass TanStack Query's `signal`, so a superseded fetch is cancelled.
- The existing 15–30 s `refetchInterval`s stay, as a safety net.
- Session, gate-reject and alert events are unchanged; they are rarer, and the ticker needs each
  one.

---

## 6. Tests and acceptance

### 6.1 Backend (pytest, in CI)

In `test_lot_geometry.py`:
- **The road extents.** `test_fixed_circulation_matches_spec_section_2_1` gets the new central-road
  extent, after the parent spec is amended (§8).
- **Feature count and order.** `test_eleven_features_in_draw_order` becomes twelve features, in the
  order plaza, road, lane, aisle.
- **New: the network is connected.** Plazas and roads form one connected network: every one shares
  an edge segment of positive length with another, and the graph has one component.
- **New: the lane path.** The lane has at least two points. Every segment lies inside the union of
  the road features, checked at 0.5 m sampling. It starts and ends on a plaza's edge.

Elsewhere:
- **`--site-only`.** A test runs `seed_site` alone and nothing else (the fleet and fee-policy steps
  are not called).
- **`sp_schemas`.** The enum test covers `lane`.
- **Types.** The regenerated `api.d.ts` passes the types gate.

### 6.2 Frontend

- `tsc --noEmit` must be clean. 2c-1 is adding it to CI; until then it runs by hand.
- The pure layout helpers (`src/components/lot-plan-geometry.ts`) and the refetch coalescer
  (`src/lib/coalesce.ts`) get unit tests in `platform/frontend/tests/`, written for Node's
  built-in runner and run by hand with `node --test`. Node 24 strips the types, so no test framework
  is added. CI does not run them yet; that belongs to 2c-1. (Clarified with the implementation plan.)
- There is still no frontend test runner. Acceptance therefore adds a **scripted browser
  measurement** of `/board` at 1920×1080 and at 1080×1920. It reads the SVG's `viewBox` and box,
  and fails if any gate or zone label's rendered font size is under 32 px. It also asserts:
  - no zone label's box intersects a road feature
  - the lane polyline and the chevrons are drawn
  - nothing on the page is focusable
- **Screenshots** of `/board` at both sizes and of the FULL states are sent to the user.
- **The user checks `/admin`**, because it needs their sign-in:
  - the drawer's two columns
  - keyboard access: Tab to a bay, Enter opens the drawer
  - the markings and pictograms in the light theme

### 6.3 Live acceptance

After the rollout (§7):
- `GET /api/public/lot-plan` returns 12 features, including one `lane`, and the central road
  reaches x = 48.
- The board shows the joined roads and markings.
- The mock still finds all 60 bays: it reads only the slot codes.

---

## 7. Rollout

The rollout is the plan's last task. It runs **before the merge**, as plan 2b's cutover did, so
that §6's acceptance checks the running code. A git-ignored compose override builds the backend
and the frontend from the worktree. The mock and the broker are not touched. (Clarified with the
implementation plan; the first draft ran the rollout after the merge.)

1. **Ask the user.** The site-only seed writes `lot_features` in the dev database, so **the plan
   pauses for the user's approval** first.
2. **Back up `spl`** with `pg_dump`.
3. **Rebuild the backend, then the frontend,** from the worktree, with `--no-deps`.
4. **Run the site-only seed** in the rebuilt backend: `python -m scripts.seed --site-only`.
5. **The boards** pick up the new geometry at their next 6-hourly reload, or at once if reloaded.
   `/admin` refetches on its own.

After the merge, the backend and the frontend are rebuilt from `main` with the base compose file
only. The database already holds the new geometry, and `main`'s `seed_site` writes the same rows.

Deploy order does not matter for correctness (§3.1, unknown kinds are skipped), but the order above
avoids a window where the backend serves a kind the running frontend does not know.

---

## 8. Documentation amendments (made by the implementation plan)

- **Parent spec §2.1.** The central road becomes x ∈ [−6, 48]. Add a row for the lane (the loop's
  centre line, one-way, in driving order).
- **2a spec:**
  - §3.1: the feature list, the lane kind, and the open-path meaning.
  - §4.1: the layers, zone labels at the outer end, bilingual gate captions with pictograms, and
    keyboard access when interactive.
  - §4.2: M6's coalesced invalidation replaces "the invalidation list gains this key".
- **Doc 06:**
  - §8.1: zone labels sit at their zone's outer end; the 32 px note gets the new measured sizes.
  - §8.2, the contrast row: FULL `#991B1B`, secondary text white/70, muted `#A1ADC0`, full white on
    red.
  - §8.2, the bilingual row: gate captions are Vietnamese over English, and the vehicle class is
    shown as a pictogram. §8.2 today names `#EF4444` while requiring 7:1; that contradiction goes.
- **2a follow-ups:**
  - Close P1 and the rest of §3 (the redesign), M6, the Task 5 minors (accessibility and the gate
    key), and the portrait header (§5).
  - The Task 5 theme item is closed as **won't fix**: `/admin` is light-only by design, and dark
    mode is out of scope.
- **Memory.** The `lot-map-design-feedback` memory is updated to point at this spec.

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| The landscape board shrinks about 8% when the labels move below the rows | Gate labels stay at about 35 px (floor 32); the acceptance measurement fails the plan if any label drops under 32 px |
| The outer-end rule is a frontend heuristic, and a future zone between two roads would fall back to "above" | The rule is written down in §3.3, and ties and edge cases keep today's placement; the acceptance check fails if any label box meets a road |
| Writing `lot_features` in the live `spl` database | Only the site step runs (`--site-only`), after a `pg_dump` backup and with the user's approval |
| An older frontend meets the new `lane` kind | Unknown kinds are skipped (§3.1), and the backend and frontend are rebuilt together |
| Conflicts with 2c-1, running in parallel | 2c-1 was told to avoid `lot_geometry.py`, `lot-plan.tsx`, `admin/page.tsx`, `board/page.tsx` and `test_lot_geometry.py`; this plan does not touch CI workflows |
| Plan 3 reads the lane path | Its meaning is documented in the contract (§2.2) and in the parent spec (§8) |

---

## 10. Out of scope

- A palette refresh:
  - asphalt tones
  - painted bay lines
  - a legend
  - separating the light theme's same-coloured plaza and road
- Zoom, pan, hover panels and filters on the map.
- A dark mode for `/admin`.
- Unity's `LotLayout`. Plan 3 generates it from `lot_geometry.py`, which now carries the joined
  road and the lane path.
- Everything in the other 2c cycles:
  - 2c-1: CI and tests
  - 2c-3: session and card rules
  - 2c-4: node lifecycle and migration 0005
  - 2c-5: document amendments beyond §8
