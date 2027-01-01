"""Read and write the statistics of the live water sensor."""

import asyncio
import datetime
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    get_last_short_term_statistics,
    get_metadata,
    statistics_during_period,
)
from homeassistant.components.recorder.tasks import RecorderTask
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import VolumeConverter

from .statistics_ledger import (
    Changes,
    HourReading,
    Row,
    merge_readings,
    readings_match_live,
)

_LOGGER = logging.getLogger(__name__)

_EPOCH = datetime.datetime.fromtimestamp(0, datetime.UTC)
_RECORDER_TIMEOUT = 60
_WRITE_ATTEMPTS = 3

# How far back to look for the row before the first reading.
_LOOK_BACK = datetime.timedelta(days=7)


class RecorderNotReadyError(Exception):
    """Home Assistant has not recorded the sensor yet, or is busy."""


class ReadingsMismatchError(Exception):
    """Detailed readings do not fit the live reading."""


class _Barrier(RecorderTask):
    """Signals that everything queued before it has been processed.

    ``Recorder.async_block_till_done`` can return while the last task is still
    running.
    """

    def __init__(self, hass: HomeAssistant, done: asyncio.Event) -> None:
        self._hass = hass
        self._done = done

    def run(self, instance: Any) -> None:  # noqa: ARG002
        """Handle the task."""
        self._hass.loop.call_soon_threadsafe(self._done.set)


@dataclass(frozen=True)
class StoredReadings:
    """Meter readings kept in a statistic."""

    unit: str
    readings: dict[datetime.datetime, float]


@dataclass(frozen=True)
class _Prepared:
    metadata: StatisticMetaData
    unit: str
    live: Row
    readings: dict[datetime.datetime, HourReading]


async def _async_wait_for_recorder(hass: HomeAssistant) -> None:
    """Wait until queued statistics are visible to a query."""
    done = asyncio.Event()
    get_instance(hass).queue_task(_Barrier(hass, done))
    try:
        async with asyncio.timeout(_RECORDER_TIMEOUT):
            await done.wait()
    except TimeoutError as error:
        msg = "The recorder is busy"
        raise RecorderNotReadyError(msg) from error


async def _async_get_metadata(
    hass: HomeAssistant,
    statistic_id: str,
) -> StatisticMetaData | None:
    def _get() -> StatisticMetaData | None:
        found = get_metadata(hass, statistic_ids={statistic_id})
        return found[statistic_id][1] if statistic_id in found else None

    return await get_instance(hass).async_add_executor_job(_get)


async def _async_get_rows(
    hass: HomeAssistant,
    statistic_id: str,
    unit: str,
    since: datetime.datetime,
) -> list[Row]:
    """Return the hourly rows since *since*, in the unit they are stored in."""

    def _get() -> list[Row]:
        # Without explicit units the values are converted to the unit the user
        # picked for the sensor.
        found = statistics_during_period(
            hass,
            since,
            None,
            {statistic_id},
            "hour",
            {VolumeConverter.UNIT_CLASS: unit},
            {"state", "sum"},
        )
        return [_to_row(row) for row in found.get(statistic_id, [])]

    return await get_instance(hass).async_add_executor_job(_get)


def _to_row(row: Mapping[str, Any]) -> Row:
    return Row(
        datetime.datetime.fromtimestamp(row["start"], datetime.UTC),
        row.get("state"),
        row.get("sum"),
    )


async def async_get_stored_readings(
    hass: HomeAssistant,
    statistic_id: str,
) -> StoredReadings | None:
    """Return all meter readings of a statistic."""
    await _async_wait_for_recorder(hass)
    metadata = await _async_get_metadata(hass, statistic_id)
    if metadata is None or not (unit := metadata["unit_of_measurement"]):
        return None
    rows = await _async_get_rows(hass, statistic_id, unit, _EPOCH)
    readings = {row.start: row.state for row in rows if row.state is not None}
    return StoredReadings(unit, readings) if readings else None


class SensorStatistics:
    """The statistic Home Assistant compiles for the live sensor."""

    def __init__(self, hass: HomeAssistant, statistic_id: str) -> None:
        """Initialize."""
        self._hass = hass
        self.statistic_id = statistic_id

    async def _async_get_live_row(self) -> Row:
        """Return the newest 5-minute row.

        Home Assistant continues its sum from this row. Without it the sum starts
        again at 0, so nothing may be imported before it exists.
        """
        found = await get_instance(self._hass).async_add_executor_job(
            get_last_short_term_statistics,
            self._hass,
            1,
            self.statistic_id,
            False,  # noqa: FBT003
            {"state", "sum"},
        )
        if not (rows := found.get(self.statistic_id)):
            msg = f"Home Assistant has no recent statistics for {self.statistic_id}"
            raise RecorderNotReadyError(msg)
        return _to_row(rows[0])

    async def async_check_ready(self) -> None:
        """Raise RecorderNotReadyError if readings cannot be imported yet."""
        await self._async_get_live_row()

    async def _async_prepare(
        self,
        readings: Mapping[datetime.datetime, HourReading],
        unit: str,
    ) -> _Prepared:
        """Convert *readings* to the stored unit and check that they fit."""
        await _async_wait_for_recorder(self._hass)
        live = await self._async_get_live_row()
        metadata = await _async_get_metadata(self._hass, self.statistic_id)
        if metadata is None or not (stored_unit := metadata["unit_of_measurement"]):
            msg = f"No metadata for {self.statistic_id}"
            raise RecorderNotReadyError(msg)

        convert = VolumeConverter.converter_factory(unit, stored_unit)
        converted = {
            start.astimezone(datetime.UTC): HourReading(
                convert(reading.reading),
                None if reading.usage is None else convert(reading.usage),
            )
            for start, reading in readings.items()
        }
        if converted and live.state is not None:
            newest = converted[max(converted)].reading
            if not readings_match_live(newest, live.state):
                msg = (
                    f"newest detailed reading {newest:.2f} {stored_unit}, "
                    f"current reading {live.state:.2f} {stored_unit}"
                )
                raise ReadingsMismatchError(msg)
        return _Prepared(metadata, stored_unit, live, converted)

    async def async_check_readings(
        self,
        readings: Mapping[datetime.datetime, HourReading],
        unit: str,
    ) -> None:
        """Raise an error if *readings* could not be imported."""
        await self._async_prepare(readings, unit)

    async def async_merge(
        self,
        readings: Mapping[datetime.datetime, HourReading],
        unit: str,
        *,
        repair_older: bool = False,
    ) -> Changes:
        """Merge hourly meter readings given in *unit* into the statistic.

        *repair_older* also recalculates the rows before the first reading.

        The total is adjusted and the rows are written by two recorder tasks. Home
        Assistant only logs it when one of them fails, which would leave a wrong
        total. So this returns after the result was read back.
        """
        changes = await self._async_merge_once(readings, unit, repair_older)
        remaining = changes
        for _ in range(_WRITE_ATTEMPTS):
            if not remaining.rows and not remaining.shift:
                return changes
            remaining = await self._async_merge_once(readings, unit, repair_older)
        msg = f"Statistics of {self.statistic_id} could not be written"
        raise RecorderNotReadyError(msg)

    async def _async_merge_once(
        self,
        readings: Mapping[datetime.datetime, HourReading],
        unit: str,
        repair_older: bool,
    ) -> Changes:
        prepared = await self._async_prepare(readings, unit)
        converted, live = prepared.readings, prepared.live
        stored_unit = prepared.unit
        first = (
            _EPOCH if repair_older else min(converted, default=live.start - _LOOK_BACK)
        )
        rows = await _async_get_rows(
            self._hass,
            self.statistic_id,
            stored_unit,
            max(first - _LOOK_BACK, _EPOCH),
        )
        if not repair_older and not any(row.start < first for row in rows):
            rows = await _async_get_rows(
                self._hass,
                self.statistic_id,
                stored_unit,
                _EPOCH,
            )
        earlier = [row for row in rows if row.start < first]
        changes = merge_readings(
            [row for row in rows if row.start >= first],
            converted,
            live,
            earlier[-1] if earlier else None,
        )
        self._write(prepared.metadata, stored_unit, changes)
        return changes

    def _write(
        self,
        metadata: StatisticMetaData,
        unit: str,
        changes: Changes,
    ) -> None:
        if changes.shift_from is not None:
            # Also moves the 5-minute rows, so Home Assistant continues from the
            # corrected total.
            get_instance(self._hass).async_adjust_statistics(
                self.statistic_id,
                changes.shift_from,
                changes.shift,
                unit,
            )
        if changes.rows:
            async_import_statistics(
                self._hass,
                metadata,
                [
                    StatisticData(start=row.start, state=row.state, sum=row.sum)
                    for row in changes.rows
                    if row.state is not None and row.sum is not None
                ],
            )
        if changes.rows or changes.shift_from is not None:
            _LOGGER.debug(
                "%s: wrote %d rows, moved later totals by %.3f",
                self.statistic_id,
                len(changes.rows),
                changes.shift,
            )

    async def async_clear(self) -> None:
        """Delete the statistic. Home Assistant starts a new one by itself."""
        get_instance(self._hass).async_clear_statistics([self.statistic_id])
        await _async_wait_for_recorder(self._hass)
