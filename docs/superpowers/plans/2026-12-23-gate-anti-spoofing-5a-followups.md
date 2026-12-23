# Plan 5a follow-ups: rules and guard

This file lists what plan 5a delivered, what its acceptance on a throwaway stack found, what is open, and
what plans 5b and 5c build on. The design is
`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`; the plan is
`docs/superpowers/plans/2026-12-23-gate-anti-spoofing-5a-rules-and-guard.md`.

## 1. What plan 5a delivered

- **The look decides at the exit.** When the plate matches but the vehicle is clearly different, the barrier
  stays closed (`appearance_mismatch`). When the comparison is only unsure, the barrier opens and the session
  is flagged. Each verdict carries its reasons in words. Motorbikes with a low similarity only warn, until the
  setting "Hold motorbikes on low similarity" is turned on.
- **A plate that is already inside** raises one alert at the entry, never blocks it, and holds each of the
  sessions at the exit until a guard has looked at that vehicle (`duplicate_plate_cases`, migration `0008`).
- **The guard's answer.** Every hold asks one question, right or wrong vehicle. "Wrong vehicle" keeps the
  barrier closed and can be undone; opening such a vehicle needs an operator and a note. A parked vehicle can
  be checked, marked wrong, or have its session closed when it is no longer in the lot; a vehicle that was
  only warned about can be answered after it left.
- **The counts.** Recognition, Evaluate, "Gate checks": holds, warnings, answers, the false-alarm share with
  its 95 % interval and the median hold, for gate cameras and for uploads apart. Simulated camera sessions are
  not counted.
- **Both simulators** swap a vehicle (0.2 % of the trips) and copy a plate (0.15 %); the plate mismatch share
  went down from 1 % to 0.5 %, so that the holds an hour stay as they were.

## 2. Acceptance (2026-12-23)

Project `spl-5a`, ports 15432, 11883, 18000 and 13000, its own generated secrets, the recognizer image and the
model files of the live stack mounted read-only. Removed afterwards.

**Gates:** on the final code (`a93b017`) lint, schemas, backend, recognizer, contract, frontend (132 tests),
build, db (271 tests) and unity (111 tests) pass. The ml gate was skipped: this worktree has no `ml/.venv`, and 5a
does not touch `ml/`.

**Photos, without a simulator at the gates.** Cars from VTID2 with a synthetic plate pasted on, sent through
the Recognition page (the first pair) and its API (the others):

| Scenario | Session | Result |
|---|---|---|
| One photo in and out | 774 | left, `match` 1.00 |
| The same pickup, two photos | 767 | left with a warning: similarity 0.97, but the colour was read blue, then silver |
| White hatchback in, black SUV out, same plate | 768 | left with a warning: similarity 0.702, just above the limit of 0.70 |
| White sedan in, black SUV out, same plate | 769 | held, similarity 0.68; "Wrong vehicle", then opened with a note |
| One plate on two cards | 770, 771 | one alert; 770 was checked while parked and left freely; 771 was held, marked wrong, undone, opened as right: `both_right` |
| A session left behind, the vehicle back again | 772, 773 | 772 closed from the review queue: `stale_session`; 773 left freely |

Sessions 767 and 768 show where the limits are. A weak colour read is enough for a warning on an honest car, and
two cars that a person tells apart at a glance can stay above 0.70, so they are flagged and not held. Neither is rare:
in the design's measurement (appendix A) the colours of 3.8 % of the same-car pairs did not fit, up to a third of them
after a change of light, and the similarity of two different cars had a median of 0.695, so about half of such pairs
are not held by the similarity. A colour and a body type that both clearly differ still hold them.

**The mock, on the shipped shares** (30 minutes each, on this PC beside the live stack):

| | Branch | `main` |
|---|---|---|
| Vehicles in | 141 | 171 |
| Holds | 7 (6 unreadable plates, 1 plate mismatch) | 6 (unreadable plates) |
| Holds still open at the end | none | none |
| Motorbike exit queue, mean and longest | 4.8 and 17 | 6.5 and 20 |
| Errors in the logs | none | none |

The two ran one after the other, with the same arrival rates; the arrivals are random, about 170 in 30 minutes. The
last minutes of the run on `main` shared the PC with the checks.
One such run is noisy, so the same traffic code was also run in virtual time against the shipped exit
rules, 60 runs of 6 hours for each side:

| | Branch | `main` |
|---|---|---|
| Holds an hour | 15.1 | 15.2 |
| of these: duplicate plate, appearance | 0.99, 0.59 | none |
| Motorbike exit queue, mean | 25.4 | 28.6 |
| Motorbike exit queue, longest (median of the runs) | 71 | 68 |

**The mock with both shares at 0.05** (28 minutes): 11 holds, 5 for a duplicate plate, 4 for the look and 2 for an
unreadable plate. The simulated guard released ten of them after 71 to 120 seconds. The eleventh was still
waiting when the simulator was restarted, and the restart closed it with the other open sessions. No log had an
error.

**In the browser:** the held panel (held, marked wrong), the parked view of the review queue and the settings switch in
both themes; the view of a vehicle that has left, the session sheet with its link to the other session, and the Gate
checks card in the light one. Enter pressed right
after an answer confirms nothing.

Found there and fixed: a settled case said "This vehicle had a copied plate" on the photo of the honest one (it
names the session now), the held panel said "looks different" twice, and the review queue stayed stale after a
lost connection.

## 3. What was not run

- **A real gate camera.** None sends a photo yet (plan 5b), so every figure here comes from uploads or simulators.
- **Motorbike photos.** There are none with two shots of the same motorbike, so the motorbike hold stays off.
- **A fee on a session closed by staff.** The test stack charged 0 in every case.
- **Unity against a running platform.** Its EditMode tests ran; a soak in Play mode did not.

## 4. For plan 5b (the gate's photo)

- **A car against a motorbike.** It counts as a different body type, but it holds only when the similarity is
  low or the colours differ too (design, section 14). Decide it once the platform picks the vehicle by the
  gate's lane: until then a car behind a motorbike could be compared in its place.
- **The review page shows a plate crop** when a camera stored one. A crop cannot answer "right vehicle?"; show
  the gate's photo.
- `_origin` in `gate_check_stats.py` calls every session with an entry that is not an upload "camera"; a new
  origin needs a look there. A session with a camera entry and an uploaded exit counts as camera.
- `settingsBody` in `recognition-settings.ts` sends only the settings it knows. A setting added to the API and
  not to `GROUPS` would fall back to its default on the next save.

## 5. For plan 5c (docs and rollout)

- Doc `02` FR-4.5, FR-4.11 and FR-4.13 and doc `06` line 693 (ruling P4) still describe the old rule: the look only
  flags. `platform/README.md` line 212 still calls the button "Release".
- **Rollout.** Migration `0008` runs in the backend's entrypoint. Rebuild the backend, the frontend and the mock
  together; an old dashboard tab needs a reload (it shows an empty hold reason and cannot release a vehicle marked
  wrong).
- **Rollback.** First settle what only `0008` knows: release every vehicle held for its look or for a duplicate
  plate (the downgrade refuses while there is one), and deal by hand with parked vehicles marked wrong, because
  the downgrade forgets the mark without a word. Then `alembic downgrade 0007` (ask first), then the old images.
  The answers, the cases and the duplicate-plate alerts are lost.

## 6. Small points left open

**Wording**
- A weak body type that agrees does not count when the two views differ, but its reason does not say so.
- "Similarity 0.70 (below 0.70)" can appear for 0.699.
- An answered vehicle that has left stays in the queue until someone confirms it.

**Engine**
- A card used at two gates in the same moment takes the card row and the duplicate lock in opposite orders. The
  entry's savepoint survives it.
- After a settle that failed at a release, only the other vehicle's side can close the case.
- The median hold compares the node's clock with the server's; this matters with a real node.
- The audit line of a corrected plate says `needs_review` [true, false] when a new case keeps it true.
- The condition of the review queue is written twice (`sessions.py`, `stats.py`).

**Dashboard**
- Two quick clicks on sessions can show the earlier one (`openSession` in the sessions page).
- A live event can cancel the refetch that an answer waits for, so Confirm may be enabled on the old list for a moment.
- After a hidden browser tab comes back, a hold it missed can be up to 15 seconds late in the review queue.
- The session sheet leaves a band of 14 px at the top of the page. This is older than 5a.

**Tests to add**
- `seed --reset` clears the cases; the lock of `on_force_closed` against a simultaneous entry; a motorbike held for
  its look sends no command; the review page passes `onAnswer` on.
