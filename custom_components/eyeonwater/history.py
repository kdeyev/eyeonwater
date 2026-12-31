"""Keep detailed hourly history in the statistics of the live water sensor."""

import asyncio
import datetime
import logging
from collections.abc import Sequence
from itertools import pairwise
from typing import Any, TypedDict

import homeassistant.util.dt as dt_util
from aiohttp import ClientError
from homeassistant.const import Platform
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from pyonwater import Client, DataPoint, EyeOnWaterException, Meter

from .const import DOMAIN
from .sensor_statistics import (
    ReadingsMismatchError,
    RecorderNotReadyError,
    SensorStatistics,
    StoredReadings,
    async_get_stored_readings,
)
from .statistic_helper import (
    get_ha_native_unit_of_measurement,
    get_statistics_id,
    normalize_id,
    volume_conversion_factor,
)
from .statistics_ledger import HourReading, has_unit_jump

_LOGGER = logging.getLogger(__name__)

_STORAGE_VERSION = 1

# Detailed readings are published 1-2 days late, so polls always look back.
MIN_POLL_DAYS = 3
# One request per day of history. Longer gaps use a single export instead.
MAX_POLL_DAYS = 7

NEW_INSTALL_DAYS = 30
MAX_GAP_DAYS = 365
_BACKFILL_RETRY = datetime.timedelta(days=1)
_LONGEST_NORMAL_GAP = datetime.timedelta(days=1)

_DOWNLOAD_ERRORS = (EyeOnWaterException, ClientError, TimeoutError)

ISSUE_SWITCH_SOURCE = "switch_energy_source"
ISSUE_MIXED_UNITS = "mixed_units"
_MIGRATION_URL = (
    "https://github.com/kdeyev/eyeonwater/blob/master/docs/migration-v2.8.md"
)

# The old statistic could only be stored in these units.
_LEGACY_UNITS = ("gal", "L", "ft³", "m³")


class MeterHistory(TypedDict):
    """What is remembered about a meter between restarts."""

    # Readings of the old statistic have been copied.
    migrated: bool
    # Newest hour with a detailed reading. Rows do not tell who wrote them.
    newest: str | None
    # First day of history that still has to be downloaded.
    missing_since: str | None


def _error(meter: Meter, key: str, reason: object = "") -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={
            "meter": normalize_id(meter.meter_id),
            "reason": str(reason),
        },
    )


def get_export_unit(meter: Meter) -> str:
    """Return the export unit label for the meter's native unit."""
    native_unit = getattr(
        meter.native_unit_of_measurement,
        "value",
        str(meter.native_unit_of_measurement),
    )
    export_unit = {
        "gal": "Gallons",
        "cf": "Cubic Feet",
        "cm": "Cubic Meters",
    }.get(native_unit)
    if export_unit is None:
        _LOGGER.warning(
            "Unsupported native unit %s for export; using Gallons",
            meter.native_unit_of_measurement,
        )
        return "Gallons"
    return export_unit


def _to_readings(points: Sequence[DataPoint]) -> dict[datetime.datetime, HourReading]:
    """Group readings by hour. The last one in an hour is the hour's reading."""
    readings: dict[datetime.datetime, HourReading] = {}
    for point in sorted(points, key=lambda point: point.dt):
        start = dt_util.as_utc(point.dt).replace(minute=0, second=0, microsecond=0)
        usage = point.flow_value
        if usage is not None and (earlier := readings.get(start)) is not None:
            usage += earlier.usage or 0.0
        readings[start] = HourReading(point.reading, usage)
    return readings


def _get_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, MeterHistory]]:
    return Store(hass, _STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


def _issue_id(issue: str, meter_uuid: str) -> str:
    return f"{issue}_{normalize_id(meter_uuid)}"


async def async_remove_history(hass: HomeAssistant, entry_id: str) -> None:
    """Forget the meters of a removed config entry."""
    store = _get_store(hass, entry_id)
    for meter_uuid in await store.async_load() or {}:
        for issue in (ISSUE_SWITCH_SOURCE, ISSUE_MIXED_UNITS):
            ir.async_delete_issue(hass, DOMAIN, _issue_id(issue, meter_uuid))
    await store.async_remove()


def _find_recent_gap(
    hours: Sequence[datetime.datetime],
) -> datetime.datetime | None:
    """Return where the first gap of more than a day in the last year starts."""
    oldest = dt_util.utcnow() - datetime.timedelta(days=MAX_GAP_DAYS)
    return next(
        (
            before
            for before, after in pairwise(hours)
            if before > oldest and after - before > _LONGEST_NORMAL_GAP
        ),
        None,
    )


class HistoryImporter:
    """Imports detailed readings into the live sensor's statistics."""

    def __init__(self, hass: HomeAssistant, entry_id: str, client: Client) -> None:
        """Initialize."""
        self._hass = hass
        self._client = client
        self._store = _get_store(hass, entry_id)
        self._meters: dict[str, MeterHistory] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_backfill: dict[str, datetime.datetime] = {}
        self._downloaded: dict[str, list[DataPoint]] = {}
        self._mismatch_logged: set[str] = set()

    async def async_load(self) -> None:
        """Load what is remembered from earlier runs."""
        self._meters = await self._store.async_load() or {}

    def _history(self, meter: Meter) -> MeterHistory:
        return self._meters.setdefault(
            meter.meter_uuid,
            MeterHistory(migrated=False, newest=None, missing_since=None),
        )

    def _lock(self, meter: Meter) -> asyncio.Lock:
        return self._locks.setdefault(meter.meter_uuid, asyncio.Lock())

    def _statistics(self, meter: Meter) -> SensorStatistics | None:
        entity_id = er.async_get(self._hass).async_get_entity_id(
            Platform.SENSOR,
            DOMAIN,
            normalize_id(meter.meter_uuid),
        )
        return SensorStatistics(self._hass, entity_id) if entity_id else None

    def days_to_poll(self, meter: Meter) -> int:
        """Return how many days a poll has to fetch to leave no gap."""
        history = self._history(meter)
        if history["newest"] is None or not history["migrated"]:
            return MIN_POLL_DAYS
        newest = datetime.datetime.fromisoformat(history["newest"])
        # The newest day again, and one more for readings that arrived late.
        days = (dt_util.utcnow().date() - newest.date()).days + 2
        if days <= MAX_POLL_DAYS:
            return max(days, MIN_POLL_DAYS)
        self._add_missing(meter, newest)
        return MIN_POLL_DAYS

    def _add_missing(self, meter: Meter, since: datetime.datetime) -> None:
        """Remember that history since a day has to be downloaded."""
        history = self._history(meter)
        oldest = dt_util.utcnow() - datetime.timedelta(days=MAX_GAP_DAYS)
        day = max(since, oldest).date()
        if history["missing_since"] is not None:
            day = min(day, datetime.date.fromisoformat(history["missing_since"]))
        history["missing_since"] = day.isoformat()

    async def async_update(self, meter: Meter, points: Sequence[DataPoint]) -> None:
        """Import the readings of a poll, after any outstanding history."""
        # The recorder starts working when Home Assistant has started.
        if self._hass.state is not CoreState.running:
            return
        if (statistics := self._statistics(meter)) is None:
            return
        async with self._lock(meter):
            history = self._history(meter)
            try:
                await self._async_migrate(meter, statistics)
                if history["missing_since"] is not None:
                    await self._async_backfill(meter, statistics)
                await self._async_merge(meter, statistics, points)
            except RecorderNotReadyError as err:
                _LOGGER.debug("Import has to wait: %s", err)
            except ReadingsMismatchError as err:
                self._log_mismatch(meter, err)
            else:
                self._mismatch_logged.discard(meter.meter_uuid)
        await self._async_update_source_issue(meter, statistics.statistic_id)

    def _log_mismatch(self, meter: Meter, err: ReadingsMismatchError) -> None:
        first_time = meter.meter_uuid not in self._mismatch_logged
        self._mismatch_logged.add(meter.meter_uuid)
        _LOGGER.log(
            logging.WARNING if first_time else logging.DEBUG,
            "Detailed readings of meter %s do not fit its current reading, so they "
            "are not imported (%s). This is normal for a few days after a meter was "
            "replaced",
            meter.meter_id,
            err,
        )

    async def _async_merge(
        self,
        meter: Meter,
        statistics: SensorStatistics,
        points: Sequence[DataPoint],
    ) -> bool:
        """Import readings and return whether any were accepted."""
        unit = get_ha_native_unit_of_measurement(meter.native_unit_of_measurement)
        changes = await statistics.async_merge(_to_readings(points), unit)
        if changes.newest is None:
            return False
        await self._async_remember_newest(meter, changes.newest)
        return True

    async def _async_remember_newest(
        self,
        meter: Meter,
        newest: datetime.datetime,
    ) -> None:
        history = self._history(meter)
        if (known := history["newest"]) is not None:
            newest = max(newest, datetime.datetime.fromisoformat(known))
        if history["newest"] != (value := newest.isoformat()):
            history["newest"] = value
            await self._store.async_save(self._meters)

    async def _async_migrate(self, meter: Meter, statistics: SensorStatistics) -> None:
        """Copy the readings of the ``eyeonwater:`` statistic, once."""
        history = self._history(meter)
        if history["migrated"]:
            return
        await statistics.async_check_ready()
        legacy = await async_get_stored_readings(
            self._hass,
            get_statistics_id(meter.meter_id),
        )
        new_install = dt_util.utcnow() - datetime.timedelta(days=NEW_INSTALL_DAYS)
        if legacy is None:
            self._add_missing(meter, new_install)
        elif has_unit_jump(
            [legacy.readings[start] for start in sorted(legacy.readings)],
            [
                volume_conversion_factor(from_unit, to_unit)
                for from_unit in _LEGACY_UNITS
                for to_unit in _LEGACY_UNITS
                if from_unit != to_unit
            ],
        ):
            _LOGGER.warning(
                "The old statistics of meter %s contain readings in different units "
                "and are not copied",
                meter.meter_id,
            )
            self._create_issue(ISSUE_MIXED_UNITS, meter, statistics.statistic_id)
            self._add_missing(meter, new_install)
        else:
            await self._async_copy(meter, statistics, legacy)
        history["migrated"] = True
        await self._store.async_save(self._meters)

    async def _async_copy(
        self,
        meter: Meter,
        statistics: SensorStatistics,
        legacy: StoredReadings,
    ) -> None:
        unit = get_ha_native_unit_of_measurement(meter.native_unit_of_measurement)
        # Undo the conversion with the factor that was used to write the values.
        factor = volume_conversion_factor(legacy.unit, unit)
        changes = await statistics.async_merge(
            {
                start: HourReading(reading * factor)
                for start, reading in legacy.readings.items()
            },
            unit,
            repair_older=True,
        )
        if changes.newest is not None:
            await self._async_remember_newest(meter, changes.newest)
        if (gap := _find_recent_gap(sorted(legacy.readings))) is not None:
            self._add_missing(meter, gap)
        _LOGGER.info(
            "Copied %d hourly readings of meter %s to %s",
            len(legacy.readings),
            meter.meter_id,
            statistics.statistic_id,
        )

    async def _async_backfill(self, meter: Meter, statistics: SensorStatistics) -> None:
        """Download outstanding history. A failure is retried a day later."""
        history = self._history(meter)
        now = dt_util.utcnow()
        last = self._last_backfill.get(meter.meter_uuid)
        if last is not None and now - last < _BACKFILL_RETRY:
            return
        await statistics.async_check_ready()
        since = datetime.date.fromisoformat(str(history["missing_since"]))
        if (points := self._downloaded.get(meter.meter_uuid)) is None:
            self._last_backfill[meter.meter_uuid] = now
            try:
                # One more day, because the meter can be in another time zone.
                points = await self._async_fetch(meter, (now.date() - since).days + 2)
            except _DOWNLOAD_ERRORS as err:
                _LOGGER.warning(
                    "Could not download history since %s for meter %s: %s",
                    since,
                    meter.meter_id,
                    err,
                )
                return
        # An empty download can be a temporary problem, so it is tried again.
        if await self._async_merge(meter, statistics, points):
            self._downloaded.pop(meter.meter_uuid, None)
            history["missing_since"] = None
            await self._store.async_save(self._meters)

    async def _async_fetch(self, meter: Meter, days: int) -> list[DataPoint]:
        points: list[DataPoint]
        if days > 1:
            points = await meter.read_historical_data_range_export(
                client=self._client,
                days_to_load=days,
                export_unit=get_export_unit(meter),
            )
        else:
            points = await meter.read_historical_data(
                client=self._client,
                days_to_load=days,
            )
        return points

    async def _async_fetch_for_user(self, meter: Meter, days: int) -> list[DataPoint]:
        try:
            points = await self._async_fetch(meter, days)
        except (*_DOWNLOAD_ERRORS, ValueError) as err:
            raise _error(meter, "download_failed", err) from err
        if not points:
            raise _error(meter, "no_history")
        return points

    async def async_import_days(self, meter: Meter, days: int) -> None:
        """Import *days* of history on request of the user."""
        if (statistics := self._statistics(meter)) is None:
            raise _error(meter, "not_ready")
        async with self._lock(meter):
            try:
                await statistics.async_check_ready()
                await self._async_migrate(meter, statistics)
                points = await self._async_fetch_for_user(meter, days)
                imported = await self._async_merge(meter, statistics, points)
            except RecorderNotReadyError as err:
                raise _error(meter, "not_ready") from err
            except ReadingsMismatchError as err:
                raise _error(meter, "readings_mismatch", err) from err
        if not imported:
            raise _error(meter, "no_history")

    async def async_rebuild(self, meter: Meter, days: int) -> None:
        """Replace the statistics of the sensor with *days* of history."""
        if (statistics := self._statistics(meter)) is None:
            raise _error(meter, "not_ready")
        async with self._lock(meter):
            try:
                await statistics.async_check_ready()
                # Nothing is deleted unless the new history can be imported.
                points = await self._async_fetch_for_user(meter, days)
                await statistics.async_check_readings(
                    _to_readings(points),
                    get_ha_native_unit_of_measurement(meter.native_unit_of_measurement),
                )
                since = dt_util.utcnow() - datetime.timedelta(days=days)
                self._meters[meter.meter_uuid] = MeterHistory(
                    migrated=True,
                    newest=None,
                    missing_since=since.date().isoformat(),
                )
                # Downloaded again only if Home Assistant restarts before it has
                # started the new statistic.
                self._downloaded[meter.meter_uuid] = points
                await self._store.async_save(self._meters)
                self._last_backfill.pop(meter.meter_uuid, None)
                await statistics.async_clear()
            except RecorderNotReadyError as err:
                raise _error(meter, "not_ready") from err
            except ReadingsMismatchError as err:
                raise _error(meter, "readings_mismatch", err) from err
        # The import follows with the first poll after Home Assistant has started
        # a new statistic, about 5 minutes later.

    @callback
    def _create_issue(self, issue: str, meter: Meter, statistic_id: str) -> None:
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            _issue_id(issue, meter.meter_uuid),
            is_fixable=False,
            is_persistent=issue == ISSUE_MIXED_UNITS,
            learn_more_url=_MIGRATION_URL,
            severity=ir.IssueSeverity.WARNING,
            translation_key=issue,
            translation_placeholders={
                "old_statistic": get_statistics_id(meter.meter_id),
                "sensor": statistic_id,
            },
        )

    async def _async_update_source_issue(self, meter: Meter, statistic_id: str) -> None:
        """Ask to switch while the Energy Dashboard uses the old statistic."""
        if (
            "energy" not in self._hass.config.components
            or not self._history(meter)["migrated"]
        ):
            return
        # The integration is loaded, so this does not read from disk.
        from homeassistant.components.energy.data import (  # noqa: PLC0415
            async_get_manager,
        )

        manager = await async_get_manager(self._hass)
        preferences: dict[str, Any] = dict(manager.data or {})
        if "sources" in preferences:
            # Home Assistant 2027.1 renamed energy_sources and keeps the
            # devices of every resource in one list.
            sources = preferences["sources"]
            water_devices = [
                device
                for device in preferences.get("devices", [])
                if device.get("resource") == "water"
            ]
        else:
            sources = preferences.get("energy_sources", [])
            water_devices = preferences.get("device_consumption_water", [])
        used = {source.get("stat_energy_from") for source in sources} | {
            device.get("stat_consumption") for device in water_devices
        }
        if get_statistics_id(meter.meter_id) in used:
            self._create_issue(ISSUE_SWITCH_SOURCE, meter, statistic_id)
        else:
            ir.async_delete_issue(
                self._hass,
                DOMAIN,
                _issue_id(ISSUE_SWITCH_SOURCE, meter.meter_uuid),
            )
