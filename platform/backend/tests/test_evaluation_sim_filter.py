"""Simulated rows stay out of the comparison study unless asked for.

Doc 05 §4 is explicit: "Add a sim=true flag on every simulated payload so
simulated data can be excluded from the evaluation queries. Do not let simulated
events into the comparison study." Doc 06's Phase 6 DoD turns that into a
checkable claim: the metrics endpoint returns identical results whether or not
the simulator is running.

The Unity simulation makes this load-bearing rather than theoretical, so the
default is pinned here at the SQL level. Two things are checked:

  * every sim predicate is conditional on include_sim, and none is left
    unconditionally true - a query that ignored the flag would silently mix
    simulated and real data;
  * ground truth obeys the flag too. It did not originally, which meant a
    simulated observation could be used to score real hardware. Scoring real
    sensors against a simulation's assertions is worse than either source alone.
"""

import inspect
import re

import pytest

from app.api.v1 import evaluation

#: Every module-level SQL string the evaluation endpoints run.
SQL_SOURCES = {
    "PAIRED_SQL": str(evaluation.PAIRED_SQL),
    "LATENCY_SQL": str(evaluation.LATENCY_SQL),
}


def _inline_sql() -> dict[str, str]:
    """SQL built inside handlers (disagreements, coverage) as raw source text."""
    source = inspect.getsource(evaluation)
    return {
        "disagreements": inspect.getsource(evaluation.disagreements),
        "coverage": inspect.getsource(evaluation.coverage),
        "module": source,
    }


ALL_SQL = {**SQL_SOURCES, **_inline_sql()}


@pytest.mark.parametrize("name", sorted(SQL_SOURCES))
def test_module_sql_filters_simulated_rows(name):
    """Both the sensors and the ground truth they are scored against."""
    sql = SQL_SOURCES[name]
    assert "sim" in sql, f"{name} does not mention sim at all"
    assert "CAST(:include_sim AS boolean)" in sql, (
        f"{name} filters sim unconditionally; the flag cannot reach it"
    )


def test_no_unconditional_sim_filter_remains():
    """A predicate the flag cannot reach is a query that quietly disagrees with
    the others about what data it is looking at."""
    source = inspect.getsource(evaluation)
    # Strip the guarded form, then look for anything left over.
    guarded = re.sub(r"\(CAST\(:include_sim AS boolean\) OR [a-z]*\.?sim = FALSE\)", "", source)
    leftovers = re.findall(r"sim\s*=\s*FALSE", guarded)
    assert not leftovers, f"{len(leftovers)} unconditional sim filter(s) remain"


def test_ground_truth_is_filtered_too():
    """The original bug: the gt CTE had no sim predicate, so a simulated
    observation could be paired against a real sensor reading."""
    for name, sql in SQL_SOURCES.items():
        for block in re.findall(r"WITH gt AS \((.*?)\)", sql, flags=re.S):
            assert "include_sim" in block, (
                f"{name}: ground-truth CTE does not honour include_sim"
            )


@pytest.mark.parametrize(
    "handler",
    [evaluation.metrics, evaluation.disagreements, evaluation.threshold_sweep, evaluation.coverage],
    ids=lambda h: h.__name__,
)
def test_include_sim_defaults_to_excluding_simulated_data(handler):
    """The default is the whole point. An endpoint that defaulted to including
    simulated rows would put them into the report by accident."""
    parameter = inspect.signature(handler).parameters.get("include_sim")
    assert parameter is not None, f"{handler.__name__} has no include_sim parameter"

    # FastAPI Query default carries the value.
    default = parameter.default
    value = getattr(default, "default", default)
    assert value is False, f"{handler.__name__} defaults to include_sim={value}"


def test_every_handler_that_runs_paired_sql_binds_the_parameter():
    """A missing bind is not a silent wrong answer here - asyncpg raises - but
    it would only raise when that endpoint is called, which could be in a demo."""
    for name in ("metrics", "threshold_sweep", "coverage"):
        source = inspect.getsource(getattr(evaluation, name))
        assert "PAIRED_SQL" not in source or '"include_sim"' in source, (
            f"{name} runs PAIRED_SQL without binding include_sim"
        )
