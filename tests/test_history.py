"""Tests for importing history into the live sensor, with a real recorder.

Time is simulated: states get timestamps in the past, and Home Assistant is asked
to compile each 5-minute period, as it does while running.
"""

import asyncio
import datetime
import time
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.energy.data import async_get_manager
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder import tasks as recorder_tasks
from homeassistant.components.recorder.db_schema import StatisticsShortTerm
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.components.recorder.tasks import StatisticsTask
from homeassistant.components.recorder.util import session_scope
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pyonwater import DataPoint, EyeOnWaterAPIError, NativeUnits

from custom_components.eyeonwater.const import DOMAIN
from custom_components.eyeonwater.history import HistoryImporter
from custom_components.eyeonwater.sensor_statistics import _async_wait_for_recorder
from custom_components.eyeonwater.statistic_helper import (
    convert_statistic_data,
    get_statistic_metadata,
    get_statistics_id,
)

HOUR = datetime.timedelta(hours=1)
FIVE_MINUTES = datetime.timedelta(minutes=5)
# Older than the days the recorder catches up on when it starts.
T0 = datetime.datetime.now(datetime.UTC).replace(
    minute=0,
    second=0,
    microsecond=0,
) - datetime.timedelta(days=60)

OTHER_SENSOR = "sensor.other"
FIRST_READING = 257_000.0

Reading = Callable[[int], float]


def _usage(hour: int) -> float:
    return float(hour * 7 % 13 + (40 if hour % 24 == 7 else 0))


def _meter(hour: int) -> float:
    """Return the reading at the end of an hour."""
    if hour >= 0:
        return FIRST_READING + sum(_usage(h) for h in range(hour + 1))
    return FIRST_READING - sum(_usage(h) for h in range(hour + 1, 1))


def _late(hours: int) -> Reading:
    return lambda hour: _meter(hour - hours)


def _details(first: int, last: int, reading: Reading = _meter) -> list[DataPoint]:
    return [
        DataPoint(
            dt=T0 + HOUR * hour,
            reading=reading(hour),
            unit="GAL",
            flow_value=_usage(hour),
        )
        for hour in range(first, last)
    ]


class House:
    """A Home Assistant instance recording a water meter."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.recorder: Recorder = get_instance(hass)
        self.recorder.states_manager._oldest_ts = 1
        self.unit: str = UnitOfVolume.GALLONS
        self.meter = MagicMock()
        self.meter.meter_uuid = "UUID-1"
        self.meter.meter_id = "M1"
        self.meter.native_unit_of_measurement = NativeUnits.GAL
        self.meter.read_historical_data_range_export = AsyncMock(return_value=[])
        self.sensor = (
            er.async_get(hass)
            .async_get_or_create(
                "sensor",
                DOMAIN,
                "uuid_1",
                suggested_object_id="water_meter_m1",
            )
            .entity_id
        )
        self.importer = HistoryImporter(hass, "entry", MagicMock())
        # Most tests are about the import itself.
        self.importer._history(self.meter)["migrated"] = True

    def _set(self, entity_id: str, value: float, when: datetime.datetime) -> None:
        self.hass.states.async_set(
            entity_id,
            str(value),
            {
                "state_class": "total_increasing",
                "device_class": "water",
                "unit_of_measurement": self.unit,
            },
            timestamp=when.timestamp(),
        )

    def show(self, hour: int, value: float) -> None:
        """Update the live sensor early in an hour."""
        self._set(self.sensor, value, T0 + HOUR * hour + datetime.timedelta(minutes=2))

    def compile(self, first: int, last: int, periods: range = range(12)) -> None:
        """Let Home Assistant compile the statistics of some hours."""
        for hour in range(first, last):
            for period in periods:
                self.recorder.queue_task(
                    StatisticsTask(
                        start=T0 + HOUR * hour + FIVE_MINUTES * period,
                        fire_events=False,
                    ),
                )

    async def run(self, first: int, last: int, live: Reading = _meter) -> None:
        """Let some hours pass."""
        for hour in range(first, last):
            self.show(hour, live(hour))
            self._set(OTHER_SENSOR, hour, T0 + HOUR * hour + FIVE_MINUTES)
            self.compile(hour, hour + 1)
        await self.settle()

    async def settle(self) -> None:
        await self.hass.async_block_till_done()
        await _async_wait_for_recorder(self.hass)

    async def poll(self, points: list[DataPoint]) -> None:
        await self.importer.async_update(self.meter, points)
        await self.settle()

    async def purge_short_term(self) -> None:
        def _purge() -> None:
            with session_scope(session=self.recorder.get_session()) as session:
                session.query(StatisticsShortTerm).delete()

        await self.settle()
        await self.recorder.async_add_executor_job(_purge)

    async def rows(
        self,
        statistic_id: str | None = None,
        kind: str = "change",
    ) -> dict[int, float]:
        """Return hourly values as the Energy Dashboard gets them."""
        statistic_id = statistic_id or self.sensor
        await self.settle()
        found = await self.recorder.async_add_executor_job(
            lambda: statistics_during_period(
                self.hass,
                datetime.datetime.fromtimestamp(0, datetime.UTC),
                None,
                {statistic_id},
                "hour",
                {"volume": UnitOfVolume.GALLONS},
                {kind},
            ),
        )
        return {
            round((row["start"] - T0.timestamp()) / 3600): row[kind]
            for row in found.get(statistic_id, [])
        }

    async def assert_usage(
        self,
        first: int,
        last: int,
        usage: Callable[[int], float] = _usage,
    ) -> None:
        """Every hour shows its own usage, and nothing else is in there."""
        rows = await self.rows()
        assert list(rows) == list(range(first, last))
        assert rows == {
            hour: pytest.approx(usage(hour), abs=0.01) for hour in range(first, last)
        }


@pytest.fixture
async def house(
    recorder_mock: Recorder,  # noqa: ARG001
    hass: HomeAssistant,
) -> House:
    """Provide Home Assistant with a recorder."""
    assert await async_setup_component(hass, "sensor", {})
    house = House(hass)
    await house.settle()
    return house


# ---------- importing ----------


async def test_details_replace_late_live_readings(house: House) -> None:
    """Hours get their real usage, and the total stays what the meter shows."""
    await house.run(0, 72, _late(3))
    total = sum((await house.rows()).values())

    await house.poll(_details(1, 40))
    assert sum((await house.rows()).values()) == pytest.approx(total)

    await house.run(72, 75, _late(3))
    rows = await house.rows()
    assert {h: rows[h] for h in range(2, 40)} == {h: _usage(h) for h in range(2, 40)}
    assert min(rows.values()) >= 0


async def test_older_history_does_not_cause_a_spike(house: House) -> None:
    """The failure of #30: later totals and Home Assistant's own have to follow."""
    await house.run(0, 30)

    await house.poll(_details(-200, 24))
    await house.run(30, 33)

    await house.assert_usage(-200, 33)


async def test_batches_in_any_order(house: House) -> None:
    """Late hours and overlaps end in the same statistics."""
    await house.run(0, 40)
    for first, last in ((10, 20), (-24, -10), (30, 38), (-12, 12), (18, 32)):
        await house.poll(_details(first, last))
    await house.run(40, 42)

    await house.assert_usage(-24, 42)


async def test_poll_without_news_writes_nothing(
    house: House,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Polls repeat the same days every 15 minutes."""
    await house.run(0, 30)
    await house.poll(_details(-20, 24))
    write = MagicMock()
    monkeypatch.setattr(
        "custom_components.eyeonwater.sensor_statistics.async_import_statistics",
        write,
    )

    await house.poll(_details(-20, 24))

    write.assert_not_called()


async def test_restart_does_not_cost_other_sensors_their_statistics(
    house: House,
) -> None:
    """Hours Home Assistant still has to catch up on are not inserted."""
    await house.run(0, 10)
    house.show(18, _meter(17))
    house._set(OTHER_SENSOR, 18, T0 + HOUR * 18)

    await house.poll(_details(0, 18))
    house.compile(10, 18)
    await house.run(18, 20)
    await house.poll(_details(0, 18))
    await house.run(20, 21)

    assert set(await house.rows(OTHER_SENSOR)) >= set(range(18))
    rows = await house.rows()
    assert {h: rows[h] for h in range(1, 21)} == {h: _usage(h) for h in range(1, 21)}


async def test_long_outage(house: House) -> None:
    """Home Assistant starts again at 0 when its 5-minute rows have expired."""
    await house.run(0, 30)
    await house.poll(_details(-900, 28))
    await house.purge_short_term()

    await house.poll(_details(20, 100))
    await house.run(100, 102)
    assert min((await house.rows()).values()) < -1000

    await house.poll(_details(28, 100))
    await house.run(102, 104)
    await house.assert_usage(-900, 104)


async def test_replaced_meter(house: House) -> None:
    """The new meter counts from 0, first live and days later in the details."""

    def _reading(hour: int) -> float:
        if hour < 40:
            return _meter(hour)
        return sum(_usage(h) for h in range(40, hour + 1))

    await house.run(0, 60, _reading)
    before = await house.rows()
    await house.poll(_details(-24, 39, _reading))
    assert await house.rows() == before

    await house.run(60, 66, _reading)
    await house.poll(_details(-24, 62, _reading))
    await house.run(66, 67, _reading)

    await house.assert_usage(-24, 67)


async def test_details_ahead_of_live_reading_wait(house: House) -> None:
    """Home Assistant would show negative usage until the sensor caught up."""
    await house.run(0, 40, _late(12))
    await house.poll(_details(0, 36))
    await house.run(40, 45, _late(12))
    assert min((await house.rows()).values()) >= 0
    newest = house.importer._history(house.meter)["newest"]
    assert newest == (T0 + HOUR * 27).isoformat()

    await house.run(45, 47)
    await house.poll(_details(27, 45))
    rows = await house.rows()
    assert {h: rows[h] for h in range(1, 45)} == {h: _usage(h) for h in range(1, 45)}


@pytest.mark.parametrize("factor", [0.1, 0.133681, 7.48052, 10])
async def test_other_scale_is_not_imported(
    house: House,
    caplog: pytest.LogCaptureFixture,
    factor: float,
) -> None:
    """Readings that do not fit would look like meter replacements."""
    await house.run(0, 30)
    before = await house.rows()

    for _ in range(2):
        await house.poll(_details(-48, 28, lambda hour: _meter(hour) * factor))

    assert await house.rows() == before
    warnings = [
        record
        for record in caplog.records
        if record.levelname == "WARNING" and "do not fit" in record.message
    ]
    assert len(warnings) == 1


async def test_display_unit_chosen_by_user(house: House) -> None:
    """Statistics stay in the unit Home Assistant started them with."""
    await house.run(0, 30)
    house.unit = UnitOfVolume.LITERS
    await house.run(30, 33, lambda hour: _meter(hour) * 3.785411784)

    await house.poll(_details(-24, 30))
    await house.run(33, 34, lambda hour: _meter(hour) * 3.785411784)

    await house.assert_usage(-24, 34)


@pytest.mark.parametrize("lost", ["ImportStatisticsTask", "AdjustStatisticsTask"])
async def test_failed_write_is_repeated(
    house: House,
    monkeypatch: pytest.MonkeyPatch,
    lost: str,
) -> None:
    """Home Assistant drops a failed task, which would leave a wrong total."""
    await house.run(0, 30)
    task = getattr(recorder_tasks, lost)
    run = task.run
    calls = 0

    def _fail_once(self: recorder_tasks.RecorderTask, instance: Recorder) -> None:
        nonlocal calls
        calls += 1
        if calls > 1:
            run(self, instance)

    monkeypatch.setattr(task, "run", _fail_once)
    await house.poll(_details(-200, 24))
    await house.run(30, 32)

    await house.assert_usage(-200, 32)


async def test_failing_write_is_not_remembered(
    house: House,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The next poll has to start over."""
    house.importer._history(house.meter)["migrated"] = False
    _add_old_statistic(house, _details(-300, 0), UnitOfVolume.GALLONS)
    await house.run(0, 2)
    with monkeypatch.context() as context:
        context.setattr(
            recorder_tasks.ImportStatisticsTask,
            "run",
            lambda *_: None,
        )
        await house.poll([])
    assert not house.importer._history(house.meter)["migrated"]

    await house.poll([])
    rows = await house.rows()
    assert rows == {
        hour: pytest.approx(_usage(hour)) for hour in rows if hour > -300
    } | {-300: pytest.approx(0)}


# ---------- first import ----------


async def test_new_install(house: House) -> None:
    """History is downloaded once Home Assistant has started the statistic."""
    house.importer._history(house.meter)["migrated"] = False
    export = house.meter.read_historical_data_range_export
    export.return_value = _details(-100, 0)
    house.show(0, _meter(0))
    await house.poll([])
    export.assert_not_awaited()

    house.compile(0, 1)
    await house.settle()
    await house.poll([])
    assert export.await_args.kwargs["days_to_load"] == 32

    await house.run(1, 4)
    await house.poll([])
    export.assert_awaited_once()
    await house.assert_usage(-100, 4)


@pytest.mark.parametrize(
    "result",
    [
        {"side_effect": EyeOnWaterAPIError("busy")},
        {"side_effect": ClientError("no connection")},
        {"return_value": []},
    ],
)
async def test_unsuccessful_download_is_repeated_daily(
    house: House,
    freezer: FrozenDateTimeFactory,
    result: dict,
) -> None:
    """It is a heavy request, but no day may get lost."""
    house.importer._history(house.meter)["migrated"] = False
    export = AsyncMock(**result)
    house.meter.read_historical_data_range_export = export
    await house.run(0, 30)

    for _ in range(3):
        await house.poll(_details(0, 28))
    export.assert_awaited_once()
    assert (await house.rows())[20] == _usage(20)

    freezer.tick(datetime.timedelta(days=2))
    export.side_effect = None
    export.return_value = _details(-50, 28)
    await house.poll(_details(0, 28))
    assert export.await_args.kwargs["days_to_load"] == 34
    assert house.importer._history(house.meter)["missing_since"] is None
    await house.assert_usage(-50, 30)


def _add_old_statistic(house: House, points: list[DataPoint], unit: str) -> str:
    """Write what versions before 2.8.0 wrote: the reading as total."""
    factor = 1.0 if unit == UnitOfVolume.GALLONS else 3.78541
    async_add_external_statistics(
        house.hass,
        get_statistic_metadata(house.meter, unit),
        convert_statistic_data(points, factor),
    )
    return get_statistics_id(house.meter.meter_id)


@pytest.mark.parametrize("unit", [UnitOfVolume.GALLONS, UnitOfVolume.LITERS])
async def test_upgrade_copies_old_statistic(house: House, unit: str) -> None:
    """The copy has no spike in its first hour, and the original is untouched."""
    house.importer._history(house.meter)["migrated"] = False
    old = _add_old_statistic(house, _details(-300, 20), unit)
    before = await house.rows(old, "sum")
    await house.run(30, 32)

    await house.poll(_details(10, 28))
    await house.run(32, 33)
    await house.poll(_details(10, 32))

    rows = await house.rows()
    expected = {hour: _usage(hour) for hour in range(-299, 33)}
    assert {h: rows[h] for h in expected} == pytest.approx(expected, abs=0.5)
    assert rows[-300] == pytest.approx(0)
    assert await house.rows(old, "sum") == before
    house.meter.read_historical_data_range_export.assert_not_awaited()


async def test_upgrade_fills_gap_from_before(house: House) -> None:
    """The old statistic lost hours when Home Assistant was off for some days."""
    house.importer._history(house.meter)["migrated"] = False
    _add_old_statistic(
        house,
        _details(-300, -200) + _details(-50, 0),
        UnitOfVolume.GALLONS,
    )
    export = house.meter.read_historical_data_range_export
    export.return_value = _details(-220, 0)
    await house.run(0, 2)

    await house.poll([])

    export.assert_awaited_once()
    rows = await house.rows()
    assert {h: rows[h] for h in range(-220, 2)} == {
        hour: pytest.approx(_usage(hour)) for hour in range(-220, 2)
    }


async def test_upgrade_replaces_leftovers_of_old_versions(house: House) -> None:
    """Up to 2.5.x imported absolute totals under the sensor's own ID."""
    house.importer._history(house.meter)["migrated"] = False
    await house.run(0, 2)
    async_import_statistics(
        house.hass,
        {
            **get_statistic_metadata(house.meter),
            "source": "recorder",
            "name": None,
            "statistic_id": house.sensor,
        },
        convert_statistic_data(_details(-300, -200)),
    )
    _add_old_statistic(house, _details(-250, 0), UnitOfVolume.GALLONS)

    await house.poll([])
    await house.run(2, 4)

    rows = await house.rows()
    assert rows.pop(-300) == pytest.approx(0)
    assert rows == {hour: pytest.approx(_usage(hour)) for hour in range(-299, 4)}


async def test_upgrade_waits_for_pending_statistics(
    house: House,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A slow recorder must not make the old statistic look empty."""
    house.importer._history(house.meter)["migrated"] = False
    await house.run(0, 2)
    run = recorder_tasks.ImportStatisticsTask.run

    def _run_slowly(
        self: recorder_tasks.ImportStatisticsTask,
        instance: Recorder,
    ) -> None:
        time.sleep(0.3)
        run(self, instance)

    monkeypatch.setattr(recorder_tasks.ImportStatisticsTask, "run", _run_slowly)
    _add_old_statistic(house, _details(-100, 0), UnitOfVolume.GALLONS)

    await house.poll([])

    assert set(await house.rows()) == set(range(-100, 2))
    house.meter.read_historical_data_range_export.assert_not_awaited()


async def test_mixed_units_are_not_copied(house: House) -> None:
    """There is no way to tell which readings are right."""
    house.importer._history(house.meter)["migrated"] = False
    _add_old_statistic(
        house,
        _details(-300, -200) + _details(-200, 0, lambda hour: _meter(hour) * 3.78541),
        UnitOfVolume.GALLONS,
    )
    house.meter.read_historical_data_range_export.return_value = _details(-50, 0)
    await house.run(0, 2)

    await house.poll([])
    await house.run(2, 3)

    await house.assert_usage(-50, 3)
    assert ir.async_get(house.hass).async_get_issue(DOMAIN, "mixed_units_uuid_1")


# ---------- polling ----------


@pytest.mark.parametrize(
    ("age", "days", "missing"),
    [
        (None, 3, None),
        (0, 3, None),
        (2, 4, None),
        (5, 7, None),
        (6, 3, 6),
        (500, 3, 365),
    ],
)
async def test_days_to_poll(
    house: House,
    age: int | None,
    days: int,
    missing: int | None,
) -> None:
    """Polls start at the newest detailed day; an export closes longer gaps."""
    history = house.importer._history(house.meter)
    now = datetime.datetime.now(datetime.UTC)
    if age is not None:
        history["newest"] = (now - datetime.timedelta(days=age)).isoformat()

    assert house.importer.days_to_poll(house.meter) == days
    assert history["missing_since"] == (
        (now - datetime.timedelta(days=missing)).date().isoformat() if missing else None
    )


async def test_memory_survives_restart(house: House) -> None:
    """The copy is made only once."""
    await house.run(0, 30)
    await house.poll(_details(0, 28))

    restarted = HistoryImporter(house.hass, "entry", MagicMock())
    await restarted.async_load()

    assert restarted._history(house.meter) == {
        "migrated": True,
        "newest": (T0 + HOUR * 27).isoformat(),
        "missing_since": None,
    }


# ---------- actions ----------


async def test_import_action(house: House) -> None:
    """The action imports the requested range."""
    await house.run(0, 30)
    export = house.meter.read_historical_data_range_export
    export.return_value = _details(-200, 28)

    await house.importer.async_import_days(house.meter, 10)
    await house.run(30, 31)

    assert export.await_args.kwargs["days_to_load"] == 10
    await house.assert_usage(-200, 31)


@pytest.mark.parametrize(
    ("result", "key"),
    [
        ({"side_effect": EyeOnWaterAPIError("busy")}, "download_failed"),
        ({"side_effect": ClientError("no connection")}, "download_failed"),
        ({"return_value": []}, "no_history"),
        (
            {"return_value": _details(0, 28, lambda hour: _meter(hour) * 10)},
            "readings_mismatch",
        ),
    ],
)
@pytest.mark.parametrize("action", ["async_import_days", "async_rebuild"])
async def test_failed_action_changes_nothing(
    house: House,
    action: str,
    result: dict,
    key: str,
) -> None:
    """The user is told, and a rebuild has not deleted anything."""
    await house.run(0, 30)
    before = await house.rows()
    house.meter.read_historical_data_range_export = AsyncMock(**result)

    with pytest.raises(HomeAssistantError) as error:
        await getattr(house.importer, action)(house.meter, 10)

    assert error.value.translation_key == key
    assert await house.rows() == before


async def test_action_before_first_recording(house: House) -> None:
    """There is nothing to merge into yet."""
    with pytest.raises(HomeAssistantError) as error:
        await house.importer.async_import_days(house.meter, 10)

    assert error.value.translation_key == "not_ready"


async def test_rebuild(house: House) -> None:
    """Damaged statistics are replaced."""
    await house.run(0, 30)
    get_instance(house.hass).async_adjust_statistics(
        house.sensor,
        T0 + HOUR * 10,
        5000,
        UnitOfVolume.GALLONS,
    )
    house.meter.read_historical_data_range_export.return_value = _details(-20, 28)

    await house.importer.async_rebuild(house.meter, 3)
    assert await house.rows() == {}
    # The history that replaces the deleted one is already there.
    export = house.meter.read_historical_data_range_export
    export.side_effect = EyeOnWaterAPIError("busy")

    await house.run(30, 32)
    await house.poll(_details(20, 30))
    await house.run(32, 33)
    await house.assert_usage(-20, 33)


# ---------- Energy Dashboard ----------


@pytest.fixture
def energy(house: House, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """Provide Energy Dashboard settings."""
    manager = SimpleNamespace(data=None)
    monkeypatch.setattr(
        "homeassistant.components.energy.data.async_get_manager",
        AsyncMock(return_value=manager),
    )
    house.hass.config.components.add("energy")
    yield manager
    house.hass.config.components.remove("energy")


async def test_switch_notice_follows_energy_dashboard(
    house: House,
    energy: SimpleNamespace,
) -> None:
    """The notice disappears when the user has switched."""
    issues = ir.async_get(house.hass)
    issue_id = "switch_energy_source_uuid_1"
    await house.run(0, 2)

    await house.poll([])
    assert not issues.async_get_issue(DOMAIN, issue_id)

    source = {"type": "water", "stat_energy_from": "eyeonwater:water_meter_m1"}
    energy.data = {"energy_sources": [source]}
    await house.poll([])
    issue = issues.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_placeholders["sensor"] == house.sensor

    source["stat_energy_from"] = house.sensor
    await house.poll([])
    assert not issues.async_get_issue(DOMAIN, issue_id)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(
            {
                "sources": [
                    {
                        "resource": "water",
                        "type": "meter",
                        "stat_energy_from": "eyeonwater:water_meter_m1",
                    },
                ],
                "devices": [],
            },
            id="source",
        ),
        pytest.param(
            {
                "sources": [],
                "devices": [
                    {
                        "resource": "water",
                        "stat_consumption": "eyeonwater:water_meter_m1",
                    },
                ],
            },
            id="device",
        ),
    ],
)
async def test_switch_notice_reads_energy_dashboard_storage_2(
    house: House,
    energy: SimpleNamespace,
    data: dict[str, list[dict[str, str]]],
) -> None:
    """Home Assistant 2027.1 keeps sources and devices under new keys."""
    issues = ir.async_get(house.hass)
    await house.run(0, 2)

    energy.data = data
    await house.poll([])
    issue = issues.async_get_issue(DOMAIN, "switch_energy_source_uuid_1")
    assert issue.translation_placeholders["sensor"] == house.sensor


def test_energy_manager_exists() -> None:
    """The settings are read through this function."""
    assert asyncio.iscoroutinefunction(async_get_manager)
