# Plan 4d follow-ups: gate integration

This file lists what plan 4d delivered, what its acceptance on a throwaway stack found, what is open,
and what plan 4e builds on. The spec is `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md`
(sections 6.5 to 6.7, 6.9, 7.3, 7.4); the 4c follow-ups are in
`docs/superpowers/plans/2026-11-26-vehicle-recognition-4c-followups.md`.

## 1. What plan 4d delivered

- **Send to gate.** An uploaded recognition can be sent to a gate as if the gate's camera had captured
  it (`POST /api/v1/recognitions/{id}/send-to-gate`, with an optional card UID). It goes through the
  session engine's own entry points and is judged exactly like a camera capture. It answers 409 while
  a simulator drives the gate (R10): a simulated camera detection in the last 300 s, or the node online
  with simulator firmware.
- **The exit decision** (`exit_decision` in `session_rules.py`): only the plates hold the barrier
  (`plate_mismatch`, `plate_unreadable`); the appearance verdict only flags; a missing capture opens
  the barrier with one `exit_camera_outage` alert per gate (R9). A tap on a held session does not decide
  again.
- **Holds and release.** `POST /api/v1/sessions/{id}/release` (operator) closes a held session with its
  fee, records who released it and a note, and may take the plate the vehicle leaves with. The
  simulator releases through `/api/internal/sim/release`. Migration `0007`.
- **Surfaces.** Held vehicles on the overview and the review queue (with release); captures and holds on
  the session sheet; send-to-gate on the recognition page; the compare sentence for the exit decision.
- **The simulated guard (R11).** The mock and Unity release their own held vehicles 60 to 120 s after the
  hold, inside the 180 s timeout.

## 2. Acceptance on a throwaway stack (2026-11-28)

Project `spl-4d-check`, ports 18000/13000/15432/11883, models mounted read-only, seeded with
`scripts.seed`, a test admin. Torn down afterwards (containers, volumes, images, credentials file).

**Gates** (all but `unity`): lint, schemas-tests (129), backend-tests (785 passed, 174 skipped), recognizer-tests
(82 passed, 5 skipped), contract, frontend (74), build and db (174) pass. The `unity` gate was not run:
blocked by licensing (ruling R2). The `ml` gate was not requested.

**Scenarios without the mock** (API, uploads and send-to-gate, guest cards on the car lane):

| scenario | session | result |
|---|---|---|
| R5: unreadable entry, typed plate, matching exit | 4381 | closed, not held, appearance match 0.91 |
| R4: unreadable entry not fixed | 4382 | held `plate_unreadable`, a second tap still held; release recorded `acc4d`, note, plate_out and the fee; a second release answers 409 |
| P4a: typed entry, different car reads the same plate | 4383 | opened, flagged, appearance mismatch 0.57, `appearance_mismatch` alert |
| P4b: both sides read the same plate, different cars | 4384 | opened, flagged, uncertain 0.65, alert |
| R9: exit tap with no capture (card event over MQTT) | 4391, 4392 | opened, `exit_capture_missing`, exactly one `exit_camera_outage` alert for the two |

The readable plates came from the synthetic 1-line fixture pasted onto VTID2 car photos, because VTID2
photos alone never give a readable plate (61 to 81 px).

**Soak with the mock** (`--profile sim`, 20 min 51 s): 111 simulated sessions, 6 unreadable entries, 3 holds
(2 `plate_unreadable`, 1 `plate_mismatch`, all on gate-moto-out), 3 releases by the simulator
(`released_by_sim`) after 116 s, 98 s and 67 s, no hold reached the 180 s timeout, none left held, no mock
errors. Send-to-gate answered the R10 409 on all four gates, at the start and the end.

**Browser check** (built-in browser, light and dark):

- Session sheet: 4382 shows both upload captures, readable and unreadable badges, "Vehicles look alike
  (0.91)" and "Released by acc4d at ..."; 4417 (simulator-released mismatch) shows "Released by simulator"
  and "No image" for the mock's captures; 4383 shows "Typed by staff" and "Vehicles look different (0.57)".
- "Held at exit", top of the review queue: session 4506 shows the badges, gate-car-out, "Held for under 1
  min", "simulated", both captures, an unreadable entry plate and a readable exit plate. Release with a
  note worked; the card and the panel disappeared.
- **Bug found here, fixed in the final fix wave (dbc7571):** the review queue's lower detail card showed
  broken images for upload sessions, because it used a plain `<img>` and `/media` refuses `recognitions/...`
  refs by design. It now uses `capture-image` with the recognition ids. The browser re-check (an upload
  session, and a hold or release while the queue is open) is part of the 4e rollout below.
- Not checked in the browser: the send-to-gate panel UI (its API was exercised above).

## 3. Notes from the acceptance run

- **Harness step, not a defect.** Without the mock nothing reports bay states, every bay is UNKNOWN and the
  capacity check refuses every entry (`rejected_full`). The run published "free" for all 60 bays over MQTT
  before each batch; bay states also go stale after the mock stops.
- **Uploads do not acknowledge the outage alert (R8).** Only a camera capture ends an `exit_camera_outage`
  alert. The alert in the run was acknowledged by the mock's camera, with no user.
- **The 120 s exit-capture window.** An exit capture with no matching tap, or sent again after a hold, stays
  unlinked for 120 s and becomes the next tap's capture. Two R9 attempts picked up leftover captures for that
  reason; a clean R9 needs 130 s with no unlinked exit detections.
- **98 `link_ambiguous` alerts in 20 minutes** from the simulator's slot linking. Not plan 4d, but high; worth
  a look. The other alerts: `tag_vehicle_mismatch` 4, `node_offline` 3, `plate_unreadable` 2,
  `plate_mismatch` 1.
- After the mock stops, send-to-gate keeps answering 409 for 300 s.

## 4. Rollout for plan 4e (spec section 12)

1. Migration `0007` (the backend's entrypoint runs `alembic upgrade head`; the live database is at `0006`).
2. Rebuild and restart the backend, the frontend and the mock (the mock carries the simulated guard). Unity
   needs its own build; its gate is blocked by licensing.
3. Rollback: first release every held session (`POST /release`, or force-close), then `alembic downgrade 0006`
   (ask first), then redeploy the previous images. The downgrade now refuses (with a message naming the
   problem) while any session is held, so the rollback releases them first; force-close still works under `0006`
   for a session that slipped through. Upgrading backfills sessions held before 4d: an OPEN session with an
   exit gate becomes `plate_mismatch`, and a plate staff corrected becomes a manual, readable entry.
4. After the deploy, check the review queue in the browser:
   - an upload session shows both captures;
   - a hold or a release while the queue is open leaves the cursor and the typed plate where they were.
5. Run the `unity` gate once Unity Hub is signed in.
   - Fold into it `ReleasedExitFinishesAsLeft`: send the OPEN after the release tick and assert that the card is freed.
   - Add a C# test of PlatformApi's status mapping.

## 5. Left for 4e from the reviews

The final whole-branch review found no Critical issues. Its Important findings are all fixed (9e65f05,
dbc7571). Still open:

**Rules and contract**
- PATCH treats any typed plate as readable. Release uses `is_valid_plate`. Pick one rule. Both fail closed:
  a bad typed plate holds as a mismatch.
- On a held session, a PATCH of `plate_in` stores the plate without making it manual.
- `GateEvent.plate_issues` should say that a node whose ANPR did not run sends `["inference_failed"]`.
  Without it, a plate-less capture holds every exit (FR-1.5).

**Surfaces**
- Order the held list by `held_at`, not by entry time.
- In the review queue, Enter after clicking a queue item or Skip activates that button instead of
  confirming.
- A stale 409 notice can outlive a held list that never loads.
- The hand-written `ParkingSession` type duplicates `api.d.ts`.

**Engine**
- `session_engine.py` is about 1200 lines. Move the exit helpers into their own module.
- The appearance lookup takes 3 queries for an upload.
- An engine exception after the engine's internal commit leaves the send without an audit row.
- Streak dedupe is check-then-insert. A partial unique index would close it.
- Out-of-order captures across two cars in one lane are both misjudged. Both fail closed.
- The SessionOut recognition-id subqueries probe every detections chunk. Add a time bound if it gets slow.

**Tests to add**
- A property test that `plate_readable == event_readable(plate_issues_from(...))`.
- End-to-end tests of a tag with a differing appearance, and of UNCERTAIN.
- A compare test with no plate or no vehicle on a side.
- Restore the "valid confusable is unflagged" proof.
- ReleaseIn plate boundary tests.
- A test that a normal exit emits no `RequestRelease`.
- A test of the release payload.

**Simulators**
- A hung release request can stall the mock's journey loop for up to 5 s.
- Unity does not cancel an in-flight release when Play stops.
