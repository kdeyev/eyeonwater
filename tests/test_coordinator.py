"""Tests for the EyeOnWater coordinator."""

import datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from pyonwater import EyeOnWaterAPIError

from custom_components.eyeonwater.coordinator import EyeOnWaterData

from .conftest import _make_hass

# Older than the fake readings.
OLD_IMPORT = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)


@pytest.fixture
def eow_data(mock_account, mock_client) -> EyeOnWaterData:
    """Build an EyeOnWaterData instance with mocked deps."""
    hass = _make_hass()
    config_entry = MagicMock()
    config_entry.options = {}
    with (
        patch(
            "custom_components.eyeonwater.coordinator.aiohttp_client.async_get_clientsession",
        ),
        patch(
            "custom_components.eyeonwater.coordinator.Client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eyeonwater.coordinator.get_last_imported_time",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        data = EyeOnWaterData(hass, mock_account, config_entry)
    data.history = _make_history()
    return data


def _make_history() -> MagicMock:
    history = MagicMock()
    history.async_load = AsyncMock()
    history.async_update = AsyncMock()
    history.async_import_days = AsyncMock()
    history.async_rebuild = AsyncMock()
    history.days_to_poll.return_value = 4
    return history


# ---------- setup ----------


@pytest.mark.asyncio
async def test_setup_fetches_meters(eow_data, mock_account) -> None:
    """setup() should populate the meters list."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await eow_data.setup()
    mock_account.fetch_meters.assert_awaited_once_with(
        eow_data.client,
        prefer_new_search=False,
    )
    assert len(eow_data.meters) == 1


@pytest.mark.asyncio
async def test_setup_passes_prefer_new_search(mock_account, mock_client) -> None:
    """setup() should pass prefer_new_search=True when option is set."""
    hass = _make_hass()
    config_entry = MagicMock()
    config_entry.options = {"prefer_new_search": True}
    with (
        patch(
            "custom_components.eyeonwater.coordinator.aiohttp_client.async_get_clientsession",
        ),
        patch(
            "custom_components.eyeonwater.coordinator.Client",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eyeonwater.coordinator.get_last_imported_time",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        data = EyeOnWaterData(hass, mock_account, config_entry)
        data.history = _make_history()
        await data.setup()
    mock_account.fetch_meters.assert_awaited_once_with(
        data.client,
        prefer_new_search=True,
    )


# ---------- read_meters ----------


@pytest.mark.asyncio
async def test_read_meters_success(eow_data) -> None:
    """read_meters should call read_meter_info + read_historical_data."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await eow_data.setup()
    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ):
        meters = await eow_data.read_meters()
    assert len(meters) == 1
    meter = meters[0]
    meter.read_meter_info.assert_awaited_once()
    meter.read_historical_data.assert_awaited()


@pytest.mark.asyncio
async def test_read_meters_meter_info_error_continues(eow_data) -> None:
    """API errors from read_meter_info should be logged, not fatal."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await eow_data.setup()
    eow_data.meters[0].read_meter_info.side_effect = EyeOnWaterAPIError("fail")

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ):
        meters = await eow_data.read_meters()
    assert len(meters) == 1
    # read_historical_data should still have been called
    eow_data.meters[0].read_historical_data.assert_awaited()


@pytest.mark.asyncio
async def test_read_meters_historical_error_continues(eow_data) -> None:
    """API errors from read_historical_data should be logged, not fatal."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await eow_data.setup()
    eow_data.meters[0].read_historical_data.side_effect = EyeOnWaterAPIError("fail")

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ):
        meters = await eow_data.read_meters()
    assert len(meters) == 1


# ---------- statistics from before 2.8.0 ----------


@pytest.mark.asyncio
async def test_read_meters_imports_statistics(eow_data) -> None:
    """read_meters should import new statistics automatically."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=OLD_IMPORT,
    ):
        await eow_data.setup()

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    call_args = mock_import.call_args[0]
    assert len(call_args) == 3  # (hass, metadata, statistics)
    assert len(call_args[2]) > 0  # at least one StatisticData row passed


@pytest.mark.asyncio
async def test_read_meters_skips_import_when_no_new_data(eow_data) -> None:
    """read_meters should skip import if no data is newer than last import."""
    last_time = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=last_time,
    ):
        await eow_data.setup()

    # The fake data point is from 2025-01-01 which is before last_time
    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    mock_import.assert_not_called()


# ---------- cost statistics import ----------


@pytest.mark.asyncio
async def test_read_meters_imports_cost_stats_when_price_set(eow_data) -> None:
    """read_meters should import cost statistics when unit_price is configured."""
    eow_data._config_entry.options = {"unit_price": 0.005}
    eow_data.hass.config.currency = "USD"

    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=OLD_IMPORT,
    ):
        await eow_data.setup()

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    # Should be called twice: once for water stats, once for cost stats
    assert mock_import.call_count == 2


@pytest.mark.asyncio
async def test_read_meters_skips_cost_stats_when_no_price(eow_data) -> None:
    """read_meters should NOT import cost statistics when no unit_price."""
    eow_data._config_entry.options = {}
    eow_data.hass.config.currency = "USD"

    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=OLD_IMPORT,
    ):
        await eow_data.setup()

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    # Only water stats, no cost stats
    mock_import.assert_called_once()


@pytest.mark.asyncio
async def test_read_meters_skips_cost_stats_when_no_currency(eow_data) -> None:
    """read_meters should skip cost statistics when no currency configured."""
    eow_data._config_entry.options = {"unit_price": 0.005}
    eow_data.hass.config.currency = ""

    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=OLD_IMPORT,
    ):
        await eow_data.setup()

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    # Only water stats, no cost stats
    mock_import.assert_called_once()


# ---------- display unit ----------


@pytest.mark.asyncio
async def test_read_meters_uses_display_unit(eow_data) -> None:
    """read_meters should pass display_unit to metadata and convert data."""
    eow_data._config_entry.options = {"display_unit": "L"}

    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=OLD_IMPORT,
    ):
        await eow_data.setup()

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    mock_import.assert_called_once()
    metadata = mock_import.call_args[0][1]
    assert metadata["unit_of_measurement"] == "L"


@pytest.mark.asyncio
async def test_read_meters_does_not_create_old_statistics(eow_data) -> None:
    """New installs only have the statistics of the sensor."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await eow_data.setup()

    with patch(
        "custom_components.eyeonwater.coordinator.async_add_external_statistics",
    ) as mock_import:
        await eow_data.read_meters()

    mock_import.assert_not_called()
    assert not eow_data.has_legacy_statistics


# ---------- history of the sensor ----------


@pytest.mark.asyncio
async def test_read_meters_passes_readings_to_history(eow_data) -> None:
    """The poll covers the days the importer asks for."""
    with patch(
        "custom_components.eyeonwater.coordinator.get_last_imported_time",
        new_callable=AsyncMock,
        return_value=None,
    ):
        await eow_data.setup()
    meter = eow_data.meters[0]

    await eow_data.read_meters()

    meter.read_historical_data.assert_awaited_once_with(
        client=eow_data.client,
        days_to_load=4,
    )
    eow_data.history.async_update.assert_awaited_once_with(
        meter,
        meter.read_historical_data.return_value,
    )


@pytest.mark.asyncio
async def test_action_continues_after_failing_meter(eow_data) -> None:
    """All meters are handled before the user sees the error."""
    first, second = MagicMock(), MagicMock()
    eow_data.meters = [first, second]
    eow_data.history.async_import_days.side_effect = [HomeAssistantError("bad"), None]

    with pytest.raises(HomeAssistantError, match="bad"):
        await eow_data.import_historical_data(30)

    assert eow_data.history.async_import_days.await_args_list == [
        call(first, 30),
        call(second, 30),
    ]
