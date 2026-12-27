"""Arithmetic for merging late meter readings into Home Assistant statistics.

Home Assistant shows usage as the difference between consecutive ``sum`` values,
and its own ``sum`` counts from the first reading it saw, not from zero on the
meter. Rows added here follow the same rule, so they can share one statistic with
the rows Home Assistant compiles from the live sensor (#30).

This module has no Home Assistant imports.
"""

import datetime
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

HOUR = datetime.timedelta(hours=1)

# Home Assistant treats a drop below 90% of the previous reading as a new meter.
RESET_RATIO = 0.9

# Detailed and live readings further apart than this are not the same scale.
MIN_LIVE_RATIO = 0.5

# A jump by a conversion factor means that the unit changed, except on a new meter
# where such steps are normal usage.
UNIT_JUMP_TOLERANCE = 0.01
MIN_JUMP_READING = 100

# Smaller differences are floating point noise.
TOLERANCE = 0.001


@dataclass(frozen=True)
class Row:
    """A stored statistics row."""

    start: datetime.datetime
    state: float | None
    sum: float | None


@dataclass(frozen=True)
class HourReading:
    """The meter reading at the end of an hour, and the usage during it."""

    reading: float
    usage: float | None = None


@dataclass(frozen=True)
class Changes:
    """What has to be written to the recorder."""

    shift: float = 0.0
    shift_from: datetime.datetime | None = None
    rows: list[Row] = field(default_factory=list)
    # The newest hour that now holds a detailed reading.
    newest: datetime.datetime | None = None


def readings_match_live(newest_reading: float, live_reading: float) -> bool:
    """Return whether detailed readings are on the same scale as the live one.

    Also false for a while after a meter is replaced, until detailed readings of
    the new meter arrive.
    """
    return (
        MIN_LIVE_RATIO * live_reading <= newest_reading
        and RESET_RATIO * newest_reading <= live_reading
    )


def has_unit_jump(readings: Sequence[float], factors: Sequence[float]) -> bool:
    """Return whether consecutive readings differ by a unit conversion factor."""
    return any(
        before > 0
        and max(before, after) >= MIN_JUMP_READING
        and any(
            abs(after / before / factor - 1) < UNIT_JUMP_TOLERANCE for factor in factors
        )
        for before, after in pairwise(readings)
    )


def _differs(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is not right
    return abs(left - right) > TOLERANCE


def _next_row(
    start: datetime.datetime,
    state: float | None,
    previous: Row | None,
    first_usage: float,
) -> Row | None:
    """Return the row following *previous* for a meter reading."""
    if previous is None or previous.state is None or previous.sum is None:
        return None if state is None else Row(start, state, first_usage)
    if state is None or RESET_RATIO * previous.state <= state < previous.state:
        # Missing, or older than a reading we already have.
        return Row(start, previous.state, previous.sum)
    if state < previous.state:
        return Row(start, state, previous.sum + state)
    return Row(start, state, previous.sum + state - previous.state)


def _first_usage(row: Row) -> float:
    """Return the usage of the first row of a statistic.

    Before 2.6.0 the meter reading was stored as sum, which showed the usage of
    the meter's whole life in the first hour.
    """
    if row.state is None or row.sum is None or not 0 <= row.sum < row.state / 2:
        return 0.0
    return row.sum


def _live_shift(live: Row, previous: Row | None) -> float:
    """Return how far the live rows are from continuing after *previous*."""
    if (
        previous is None
        or previous.state is None
        or previous.sum is None
        or live.state is None
        or live.sum is None
    ):
        return 0.0
    if live.state < RESET_RATIO * previous.state:
        expected = previous.sum + live.state
    else:
        # Can be lower than previous.sum: Home Assistant adds the next increase
        # to this value.
        expected = previous.sum + live.state - previous.state
    return expected - live.sum if _differs(expected, live.sum) else 0.0


def _accept(
    readings: Mapping[datetime.datetime, HourReading],
    stored: Mapping[datetime.datetime, Row],
    live: Row,
) -> dict[datetime.datetime, HourReading]:
    """Return the readings that can be written now; the others have to wait."""

    def _is_settled(start: datetime.datetime) -> bool:
        # A row Home Assistant has yet to write must not be inserted: its own
        # insert would then fail and take the statistics of other entities with
        # it. A later 5-minute row proves that it is done with an hour.
        return start in stored or start + HOUR <= live.start

    def _is_ahead_of_live(reading: float) -> bool:
        # Home Assistant would show negative usage until the sensor catches up.
        return live.state is not None and RESET_RATIO * reading <= live.state < reading

    return {
        start: reading
        for start, reading in readings.items()
        if _is_settled(start) and not _is_ahead_of_live(reading.reading)
    }


def merge_readings(
    stored: Sequence[Row],
    readings: Mapping[datetime.datetime, HourReading],
    live: Row,
    previous: Row | None = None,
) -> Changes:
    """Merge *readings* into the hourly rows and return what has to change.

    *stored* are the hourly rows from the first reading onwards, *previous* is the
    row before them, and *live* is the newest 5-minute row. The result does not
    depend on the order in which readings arrive.
    """
    by_start = {row.start: row for row in stored}
    accepted = _accept(readings, by_start, live)

    merged: list[Row] = []
    last = previous
    for start in sorted(by_start.keys() | accepted.keys()):
        if (reading := accepted.get(start)) is not None:
            usage = max(reading.usage or 0.0, 0.0)
            row = _next_row(start, reading.reading, last, usage)
        else:
            old = by_start[start]
            row = _next_row(start, old.state, last, _first_usage(old))
        if row is not None:
            merged.append(row)
            last = row
    if not merged:
        return Changes()

    before_live = [row for row in merged if row.start + HOUR <= live.start]
    shift = _live_shift(live, before_live[-1] if before_live else previous)

    changed = []
    for row in merged:
        before = by_start.get(row.start)
        if (
            before is None
            or before.sum is None
            or _differs(before.state, row.state)
            or _differs(before.sum + shift, row.sum)
        ):
            changed.append(row)
    return Changes(
        shift=shift,
        shift_from=merged[0].start if shift else None,
        rows=changed,
        newest=max(accepted) if accepted else None,
    )
