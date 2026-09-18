"""The KPI row's day and revenue - spec 2026-09-17 section 4.6."""

from datetime import datetime, timezone

from app.api.v1.stats import local_day_start, revenue_by_class
from sp_schemas import VehicleClass


def test_the_lot_day_starts_at_midnight_in_ho_chi_minh_city():
    # 16:59:59 UTC is 23:59:59 in Vietnam: that day began at 17:00 UTC the day before.
    assert local_day_start(datetime(2026, 9, 17, 16, 59, 59, tzinfo=timezone.utc)) == datetime(
        2026, 9, 16, 17, 0, tzinfo=timezone.utc
    )
    assert local_day_start(datetime(2026, 9, 17, 17, 0, 0, tzinfo=timezone.utc)) == datetime(
        2026, 9, 17, 17, 0, tzinfo=timezone.utc
    )


def test_utc_midnight_is_already_seven_in_the_morning_of_the_lot_day():
    assert local_day_start(datetime(2026, 9, 17, 0, 0, tzinfo=timezone.utc)) == datetime(
        2026, 9, 16, 17, 0, tzinfo=timezone.utc
    )


def test_revenue_is_summed_per_class_and_a_class_without_sessions_is_zero():
    revenue = revenue_by_class([(VehicleClass.MOTORBIKE, 26_000), (None, 5_000)])
    assert (revenue.motorbike, revenue.car) == (26_000, 0)


def test_a_null_total_counts_as_zero():
    assert revenue_by_class([(VehicleClass.CAR, None)]).car == 0
