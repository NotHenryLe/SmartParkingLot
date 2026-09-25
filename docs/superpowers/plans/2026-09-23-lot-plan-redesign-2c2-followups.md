# Plan 2c-2 follow-ups: the lot-plan redesign

This file lists what plan 2c-2 deliberately left undone. The plan is
`docs/superpowers/plans/2026-09-23-lot-plan-redesign-2c2.md`, and its spec is
`docs/superpowers/specs/2026-09-19-lot-plan-redesign-2c2-design.md`.

The items come from three places: the per-task reviews, the final whole-branch review, and its fix
wave. The execution ledger that recorded them lived in a git-ignored workspace; this file is where
they survive.

## 1. After the merge, in this order

The live backend and frontend run images built from the worktree. They must move back to `main`
before the worktree goes.

1. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout.
2. **Rebuild the backend, then the frontend, from `main`,** with only the base compose file:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build frontend
   ```

   - **No seed is needed.** `spl` already holds the new geometry, and `main`'s `seed_site` writes
     the same rows.
   - **The mock was never rebuilt,** and it still mounts `D:\SmartParkingLot\platform\sim`.
   - **This rebuild also delivers the final fix wave** (`#A1ADC0` for the stale count, the
     keyboard-only focus ring). The live frontend was last built before it.
3. **Reload any `/admin` tab** that stayed open across the cutover. An old bundle draws the new
   `lane` feature as a black shape. Boards reload their plan on every page load, so a board reload
   is enough.
4. **Remove the worktree and its branch.** Plan 2c-2 made no harness database, so there is nothing
   to drop.

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2
   git -C D:/SmartParkingLot branch -d lot-plan-2c2
   ```

## 2. The live database needs a LANE-aware backend

Since 2026-09-24, `spl.lot_features` holds one row with `kind = 'lane'`.
- **Why an old backend fails:** the backend reads `kind` through `LotFeatureKind`, in
  `platform/backend/app/models/core.py`. A backend image built without `LotFeatureKind.LANE` fails
  on that row with `LookupError`. That covers `main` before this merge, and any branch cut from it.
- **What fails with it:**
  - `/api/public/lot-plan` and `/api/v1/lot-map` return 500
  - the board loses its plan, although its counters keep working
  - a restarted mock loops in `wait_until_seeded`
- **The minimal rollback** is `DELETE FROM lot_features WHERE kind = 'lane'` in `spl`. The road
  extended to x = 48 is harmless to older code. Writing to `spl` needs the user's approval.
- **The pre-cutover backup** is `D:\SmartParkingLot-backups\spl-before-2c2.dump`. It was checked with
  `pg_restore --list`, which read all 61 tables' data. Restoring it would discard every session
  recorded since 06:49Z on 2026-09-24, so prefer the `DELETE`.
- **Follow-up:** have the backend skip unknown feature kinds on read, as the frontend already does.

## 3. Follow-ups

### Tests
- **The FULL states were never rendered from the real code.**
  - Spec §6.2 asked for screenshots of them. The plan replaced those with the brainstorm mockups and
    a grep of the colours.
  - Render `/board` once with a stubbed availability payload, for one class full and for the whole
    lot full, and show the user.
  - These changes in particular have no visual evidence: the white-on-red header, clock and footer
    (7b9dea2, b5dc171), and `#A1ADC0` (ac885fa).
- **Move the unknown-kind skip into the pure module and test it.** It is the component behaviour
  most likely to break silently. Today `isArea` lives in `lot-plan.tsx`.
  **Resolved in plan 2c-1:** `isArea` lives in `lot-plan-geometry.ts`, with a test.
- **Test broadening for the layout helpers:**
  - a direct test for `boxOf`
  - `laneChevrons` on a segment exactly 6 m long (`usable === 0`)

  **Resolved in plan 2c-1.**
- **Coalescer test broadening:** a test for `cancel()` with nothing pending. `coalesce.ts` handles
  it already.
  **Resolved in plan 2c-1.**
- **CI:** when 2c-1 brings frontend tests into CI, run `platform/frontend/tests/*.test.ts` there. The
  command is `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"`.
  **Resolved in plan 2c-1:** the `frontend` gate and job run them.

### Accessibility
- **The slot drawer has no focus management.** This predates 2c-2, in `Sheet`
  (`platform/frontend/src/components/ui.tsx`).
  - The keyboard path opens the drawer (spec §3.5), but focus stays on the bay behind
    `aria-modal`, Escape does nothing, and Tab walks up to 59 more bays before reaching Close.
  - Move focus into the dialog on open, close it on Escape, and return focus to the bay on close.
  - Consider a single tab stop for the whole plan, with arrow keys between bays.

### Code
- **`extraTop` ignores zone labels placed above their bays** (`lot-plan.tsx`). On today's lot the
  highest such label tops out at about z = 16.8 m, far under the plan's top edge at 32 m. A future
  zone near that edge could clip. Fold the zone-label tops into `extraTop`.
- **Arrow spacing** (`lot-plan-geometry.ts`, `laneChevrons`). `Math.floor(usable / 8) + 1` can space
  arrows anywhere from 8 m to nearly 16 m apart; today's lot gets 8.4–8.5 m. `Math.round` would
  stay closer to 8 m. This is latent; the arrow count on today's lot is unchanged either way.
- **`AREA_KINDS`** in `lot-plan.tsx` is typed `readonly string[]`, so a typo in it would not be
  caught. The fix is `as const satisfies readonly AreaKind[]`, plus a widening at `.includes`.
- **An inline style:** `style={{ outline: "none" }}` on the bays could become Tailwind's
  `outline-none`.
- **The board's repeated `lotFull ? "text-white" : "text-white/NN"`** (header, clock, footer) could
  share a tiny helper.
- **Refetch cancellation.** `invalidateQueries` cancels an in-flight fetch.
  - Before 2c-2, any lot-map fetch slower than the gap between events (about 0.5 s) was discarded.
    Coalescing widens that window to 1 s, and the signal now also frees the connection, so this is
    a strict improvement.
  - Revisit with `cancelRefetch: false` only if lot-map fetches slower than 1 s are actually
    observed.
- **The drawer's sizes** (`admin/page.tsx`) are fixed numbers, not derived from `Sheet`'s header and
  padding: `md:h-[calc(100dvh_-_6rem)]` and the 320 px column. Re-check them if `Sheet` changes.

## 4. Accepted as is

- **The portrait header's second line is indented 8 px.** "· SMART PARKING" keeps its `ml-2` when
  it wraps.
- **The pictograms render at about 42 × 22 px on the board.** That is below the 32 px text floor,
  but spec D7 exempts pictograms: they are markings, not text.
- **The gates come in node-id order.** The payload lists them that way (`lot_plan.py`), and nothing
  in the component depends on it.

## 5. Operational note: redis, 2026-09-24

This is not caused by 2c-2, but it was found during it.
- **What happened:** the live `smartparkinglot-redis-1` had been crash-looping since about
  2026-09-19 16:42. Its append-only file `appendonly.aof.14.incr.aof` had a 3320-byte partial final
  command, probably from an unclean shutdown. The backend reported unhealthy while redis was down.
- **The repair**, done with the user's approval:
  1. Stop redis.
  2. Archive its volume to `D:\SmartParkingLot-backups\redis-before-aof-fix.tgz`.
  3. Run `redis-check-aof --fix` on the manifest, which truncated only the partial command.
  4. Start redis.
- **Result:** all six containers returned to healthy. Redis holds only derived state (the
  availability snapshot, the slot-state cache, dedupe keys and pub/sub), so the truncation lost
  nothing durable.
