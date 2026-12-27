"""Tests for merging readings into statistics rows."""

import datetime
from itertools import pairwise, permutations

import pytest

from custom_components.eyeonwater.statistics_ledger import (
    HOUR,
    HourReading,
    Row,
    has_unit_jump,
    merge_readings,
    readings_match_live,
)

T0 = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
GAL_TO_L = 3.78541


def _at(hour: float) -> datetime.datetime:
    return T0 + HOUR * hour


def _apply(rows: list[Row], live: Row, changes) -> tuple[list[Row], Row]:
    """Do what the recorder does with the changes."""
    by_start = {
        row.start: (
            Row(row.start, row.state, row.sum + changes.shift)
            if changes.shift_from and row.start >= changes.shift_from
            else row
        )
        for row in rows
    }
    by_start.update({row.start: row for row in changes.rows})
    return (
        [by_start[start] for start in sorted(by_start)],
        Row(live.start, live.state, live.sum + changes.shift),
    )


def _usage(rows: list[Row]) -> list[float]:
    sums = [0.0, *(row.sum for row in rows)]
    return [after - before for before, after in pairwise(sums)]


def test_result_does_not_depend_on_import_order() -> None:
    """Late and overlapping batches end in the same rows."""
    readings = {_at(h): HourReading(1000 + 10 * h, 10) for h in range(6)}
    keys = list(readings)
    batches = [keys[0:2], keys[1:4], keys[4:6]]
    # Home Assistant saw the meter for the first time during hour 3.
    stored = [Row(_at(3), 1030, 5.0), Row(_at(6), 1060, 35.0)]

    for order in permutations(batches):
        rows, live = stored, Row(_at(7), 1061, 36.0)
        for batch in order:
            before = [row for row in rows if row.start < batch[0]]
            changes = merge_readings(
                [row for row in rows if row.start >= batch[0]],
                {k: readings[k] for k in batch},
                live,
                before[-1] if before else None,
            )
            rows, live = _apply(rows, live, changes)
        assert _usage(rows) == pytest.approx([10] * 7)
        assert live.sum - rows[-1].sum == pytest.approx(1)
        assert merge_readings(rows, readings, live).rows == []


def test_hour_home_assistant_has_not_written_is_held_back() -> None:
    """Inserting it would make Home Assistant's own insert fail."""
    readings = {_at(h): HourReading(1000 + h) for h in range(3)}

    changes = merge_readings([], readings, Row(_at(1.5), 1002, 2.0))

    assert [row.start for row in changes.rows] == [_at(0)]
    assert changes.newest == _at(0)


def test_older_live_reading_does_not_lower_the_total() -> None:
    """A row with an older reading is raised to the detailed one."""
    stored = [Row(_at(1), 1009.5, 9.5)]

    changes = merge_readings(
        stored,
        {_at(0): HourReading(1010, 10)},
        Row(_at(2), 1012, 12.0),
    )

    rows, _ = _apply(stored, Row(_at(2), 1012, 12.0), changes)
    assert _usage(rows) == pytest.approx([10, 0])


@pytest.mark.parametrize(
    ("newest", "live", "expected"),
    [
        (1000, 1050, True),
        (1000.7, 1000, True),
        (100, 1000, False),  # ten times smaller
        (7480, 1000, False),  # gallons instead of cubic feet
        (257_000, 12, False),  # still the old meter
    ],
)
def test_readings_match_live(newest: float, live: float, *, expected: bool) -> None:
    """Readings on another scale are recognized."""
    assert readings_match_live(newest, live) is expected


@pytest.mark.parametrize(
    ("readings", "expected"),
    [
        ([1000, 1010, 1020], False),
        ([1000, 1010, 1011 * GAL_TO_L], True),
        ([1000 * GAL_TO_L, 1001], True),
        ([257_000, 5, 19], False),  # a new meter
        ([0, 100], False),
    ],
)
def test_has_unit_jump(readings: list[float], *, expected: bool) -> None:
    """A change of unit is told apart from usage and a new meter."""
    assert has_unit_jump(readings, [GAL_TO_L, 1 / GAL_TO_L]) is expected
