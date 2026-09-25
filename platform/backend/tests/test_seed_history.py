"""The seed's motorbike history helpers - spec 2026-09-17 section 7."""

import random
from datetime import UTC, datetime, timedelta

from app.models.base import LOT_TZ
from scripts import seed

BASE = datetime(2026, 9, 1, tzinfo=UTC)


def test_occupied_series_matches_a_scan_of_every_stay():
    stays = [
        (BASE + timedelta(minutes=10), BASE + timedelta(minutes=40), 0),
        (BASE + timedelta(minutes=40), BASE + timedelta(minutes=45), 1),
        (BASE + timedelta(hours=2), BASE + timedelta(hours=3), 2),
    ]
    times = [BASE + timedelta(minutes=5 * n) for n in range(60)]
    walked = list(seed.occupied_series(stays, times))
    scanned = [seed._truth_at(stays, at) == "occupied" for at in times]
    assert walked == scanned
    assert any(walked) and not all(walked)


def test_take_free_never_books_one_bay_twice(monkeypatch):
    monkeypatch.setattr(seed, "rng", random.Random(7))
    draws = random.Random(3)
    stays = []
    for _ in range(200):
        entry = BASE + timedelta(minutes=draws.randint(0, 600))
        stays.append((entry, entry + timedelta(minutes=draws.randint(5, 120))))
    free_at = {code: BASE for code in ("M1-01", "M1-02", "M1-03")}
    booked: dict[str, list[tuple[datetime, datetime]]] = {code: [] for code in free_at}
    for entry, exit_ts in sorted(stays):
        code = seed.take_free(free_at, entry, exit_ts)
        if code is not None:
            booked[code].append((entry, exit_ts))
    for intervals in booked.values():
        for (_, first_exit), (second_entry, _) in zip(intervals, intervals[1:], strict=False):
            assert first_exit <= second_entry
    assert 0 < sum(map(len, booked.values())) < 200  # three bays cannot take them all


def test_motorbike_stays_mostly_end_the_same_day_and_few_run_late(monkeypatch):
    monkeypatch.setattr(seed, "rng", random.Random(11))
    monday = datetime(2026, 9, 14, tzinfo=LOT_TZ)
    stays = []
    for _ in range(5000):
        entry = monday + timedelta(hours=seed.moto_arrival_hour())
        stays.append((entry, seed.moto_exit(entry).astimezone(LOT_TZ)))
    assert all(exit_ts > entry for entry, exit_ts in stays)
    same_day = [(e, x) for e, x in stays if x.date() == e.date()]
    overnight = 1 - len(same_day) / len(stays)
    evening = sum(x.hour >= 18 for _, x in same_day) / len(stays)
    late = sum(x.hour >= 21 for _, x in same_day) / len(stays)
    assert 0 < overnight < 0.02, overnight
    assert 0.005 < late < 0.06, late
    assert 0.05 < evening < 0.40, evening
