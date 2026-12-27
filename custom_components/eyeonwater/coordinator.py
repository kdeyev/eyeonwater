"""EyeOnWater coordinator."""

import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import aiohttp_client
from pyonwater import (
    Account,
    Client,
    DataPoint,
    Meter,
)

from .const import CONF_DISPLAY_UNIT, CONF_PREFER_NEW_SEARCH, CONF_UNIT_PRICE
from .history import HistoryImporter
from .statistic_helper import (
    convert_cost_statistic_data,
    convert_statistic_data,
    filter_newer_data,
    get_cost_statistic_metadata,
    get_ha_native_unit_of_measurement,
    get_last_imported_time,
    get_statistic_metadata,
    volume_conversion_factor,
)

if TYPE_CHECKING:
    import datetime

_LOGGER = logging.getLogger(__name__)


class EyeOnWaterData:
    """Manages coordinatation of API data updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        account: Account,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the data coordintator."""
        self.account = account
        self._config_entry = config_entry
        websession = aiohttp_client.async_get_clientsession(hass)
        self.client = Client(websession, account)
        self.meters: list[Meter] = []
        self.hass = hass
        self._last_imported_times: dict[str, datetime.datetime | None] = {}
        self.history = HistoryImporter(hass, config_entry.entry_id, self.client)

    @property
    def has_legacy_statistics(self) -> bool:
        """Return whether ``eyeonwater:`` statistics exist from before 2.8.0."""
        return any(self._last_imported_times.values())

    async def setup(self) -> None:
        """Fetch all of the user's meters."""
        prefer_new_search = self._config_entry.options.get(
            CONF_PREFER_NEW_SEARCH,
            False,
        )
        _LOGGER.debug(
            "Setting up meters (prefer_new_search=%s)",
            prefer_new_search,
        )
        self.meters = await self.account.fetch_meters(
            self.client,
            prefer_new_search=prefer_new_search,
        )
        _LOGGER.debug("Discovered %i meter(s)", len(self.meters))

        for meter in self.meters:
            _LOGGER.debug(
                "Meter: id=%s, uuid=%s, unit=%s",
                meter.meter_id,
                meter.meter_uuid,
                meter.native_unit_of_measurement,
            )
            self._last_imported_times[meter.meter_id] = await get_last_imported_time(
                self.hass,
                meter,
            )
        await self.history.async_load()

    async def read_meters(self) -> list[Meter]:
        """Read each meter."""
        for meter in self.meters:
            try:
                await meter.read_meter_info(client=self.client)
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning(
                    "Failed to refresh meter info for %s, using cached data: %s",
                    meter.meter_id,
                    exc,
                )

            points: list[DataPoint] = []
            try:
                points = await meter.read_historical_data(
                    client=self.client,
                    days_to_load=self.history.days_to_poll(meter),
                )
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning(
                    "Failed to read historical data for %s: %s",
                    meter.meter_id,
                    exc,
                )

            try:
                self._import_meter_statistics(meter)
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning(
                    "Failed to import statistics for %s: %s",
                    meter.meter_id,
                    exc,
                )

            try:
                await self.history.async_update(meter, points)
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning(
                    "Failed to import history for %s: %s",
                    meter.meter_id,
                    exc,
                )

        return self.meters

    def _get_display_unit(self) -> str | None:
        """Return configured display unit, or None for meter native."""
        return self._config_entry.options.get(CONF_DISPLAY_UNIT) or None

    def _get_volume_factor(self, meter: Meter) -> float:
        """Return conversion factor from meter native unit to display unit."""
        display_unit = self._get_display_unit()
        if not display_unit:
            return 1.0
        native_unit = get_ha_native_unit_of_measurement(
            meter.native_unit_of_measurement,
        )
        return volume_conversion_factor(native_unit, display_unit)

    def _import_meter_statistics(self, meter: Meter) -> None:
        """Keep the statistics from before 2.8.0 up to date.

        They are only continued where they exist, unchanged, until users have
        switched to the sensor.
        """
        if not meter.last_historical_data:
            _LOGGER.debug("No historical data for meter %s", meter.meter_id)
            return

        last_imported = self._last_imported_times.get(meter.meter_id)
        if last_imported is None:
            return
        new_data = filter_newer_data(meter.last_historical_data, last_imported)

        if not new_data:
            return

        _LOGGER.info(
            "%i data points will be imported for meter %s",
            len(new_data),
            meter.meter_id,
        )
        factor = self._get_volume_factor(meter)
        statistics = convert_statistic_data(new_data, factor)
        metadata = get_statistic_metadata(meter, self._get_display_unit())
        async_add_external_statistics(self.hass, metadata, statistics)

        self._import_cost_statistics(meter, new_data)

        self._last_imported_times[meter.meter_id] = new_data[-1].dt

    def _import_cost_statistics(
        self,
        meter: Meter,
        data: list[DataPoint],
    ) -> None:
        """Import cost statistics if unit_price is configured."""
        unit_price = self._config_entry.options.get(CONF_UNIT_PRICE)
        if not unit_price or unit_price <= 0:
            return

        currency = self.hass.config.currency
        if not currency:
            _LOGGER.warning("No currency configured in HA, skipping cost statistics")
            return

        cost_statistics = convert_cost_statistic_data(data, unit_price)
        cost_metadata = get_cost_statistic_metadata(meter, currency)
        async_add_external_statistics(self.hass, cost_metadata, cost_statistics)
        _LOGGER.info(
            "%i cost data points imported (price=%s %s)",
            len(cost_statistics),
            unit_price,
            currency,
        )

    async def import_historical_data(self, days: int) -> None:
        """Import historical data (action)."""
        await self._for_each_meter(self.history.async_import_days, days)

    async def rebuild_statistics(self, days: int) -> None:
        """Replace the sensor's statistics with downloaded history (action)."""
        await self._for_each_meter(self.history.async_rebuild, days)

    async def _for_each_meter(
        self,
        action: Callable[[Meter, int], Awaitable[None]],
        days: int,
    ) -> None:
        """Run *action* for all meters, then raise the first error."""
        errors: list[HomeAssistantError] = []
        for meter in self.meters:
            try:
                await action(meter, days)
            except HomeAssistantError as err:
                _LOGGER.warning("Meter %s: %s", meter.meter_id, err)
                errors.append(err)
        if errors:
            raise errors[0]
