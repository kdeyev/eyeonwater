"""Tests that load the integration in Home Assistant with a recorder."""

import datetime
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.eyeonwater.const import DOMAIN
from custom_components.eyeonwater.sensor_statistics import _async_wait_for_recorder
from custom_components.eyeonwater.statistic_helper import (
    convert_statistic_data,
    get_statistic_metadata,
)

from .conftest import MOCK_CONFIG, FakeDataPoint, _make_meter

SENSOR = "sensor.water_meter_meter_001"


@pytest.fixture(autouse=True)
def _account(
    recorder_mock: Recorder,  # noqa: ARG001
    enable_custom_integrations: None,  # noqa: ARG001
) -> Iterator[None]:
    account = MagicMock()
    account.fetch_meters = AsyncMock(return_value=[_make_meter(meter_id="meter-001")])
    client = MagicMock()
    client.authenticate = AsyncMock()
    with (
        patch(
            "custom_components.eyeonwater.create_account_from_config",
            return_value=account,
        ),
        patch("custom_components.eyeonwater.coordinator.Client", return_value=client),
    ):
        yield


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _get_option_fields(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    form = await hass.config_entries.options.async_init(entry.entry_id)
    return {str(key) for key in form["data_schema"].schema}


async def test_new_install(hass: HomeAssistant) -> None:
    """One sensor, usable in the Energy Dashboard, and no old statistics."""
    entry = await _setup(hass)

    state = hass.states.get(SENSOR)
    assert state.attributes["state_class"] == "total_increasing"
    assert state.attributes["device_class"] == "water"
    assert hass.services.has_service(DOMAIN, "import_historical_data")
    assert hass.services.has_service(DOMAIN, "rebuild_statistics")
    assert await _get_option_fields(hass, entry) == {"prefer_new_search"}


async def test_existing_install_keeps_old_options(hass: HomeAssistant) -> None:
    """Price and unit apply to the old statistics while they exist."""
    point = FakeDataPoint()
    point.dt = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)
    async_add_external_statistics(
        hass,
        get_statistic_metadata(_make_meter(meter_id="meter-001")),
        convert_statistic_data([point]),
    )
    await _async_wait_for_recorder(hass)

    entry = await _setup(hass)

    assert await _get_option_fields(hass, entry) == {
        "unit_price",
        "display_unit",
        "prefer_new_search",
    }


async def test_unload_and_remove(hass: HomeAssistant) -> None:
    """The entry can be removed without leaving anything behind."""
    entry = await _setup(hass)

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert not hass.data[DOMAIN]
