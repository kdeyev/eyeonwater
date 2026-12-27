"""EyeOnWater integration."""

import logging

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import debounce
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from pyonwater import EyeOnWaterAuthError, EyeOnWaterException

from .config_flow import create_account_from_config
from .const import (
    DATA_COORDINATOR,
    DATA_SMART_METER,
    DEBOUNCE_COOLDOWN,
    DOMAIN,
    IMPORT_HISTORICAL_DATA_DAYS_DEFAULT,
    IMPORT_HISTORICAL_DATA_DAYS_NAME,
    IMPORT_HISTORICAL_DATA_SERVICE_NAME,
    REBUILD_STATISTICS_SERVICE_NAME,
    SCAN_INTERVAL,
)
from .coordinator import EyeOnWaterData
from .history import async_remove_history

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_DAYS_SCHEMA = vol.Schema(
    {
        vol.Optional(
            IMPORT_HISTORICAL_DATA_DAYS_NAME,
            default=IMPORT_HISTORICAL_DATA_DAYS_DEFAULT,
        ): vol.All(vol.Coerce(int), vol.Range(min=1)),
    },
)


async def async_setup(hass: HomeAssistant, _: ConfigType) -> bool:
    """Register the actions. They cover the meters of all accounts."""

    def _accounts() -> list[EyeOnWaterData]:
        accounts = [
            data[DATA_SMART_METER] for data in hass.data.get(DOMAIN, {}).values()
        ]
        if not accounts:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="not_loaded",
            )
        return accounts

    async def _async_handle(call: ServiceCall) -> None:
        errors: list[HomeAssistantError] = []
        for account in _accounts():
            if call.service == REBUILD_STATISTICS_SERVICE_NAME:
                action = account.rebuild_statistics
            else:
                action = account.import_historical_data
            try:
                await action(call.data[IMPORT_HISTORICAL_DATA_DAYS_NAME])
            except HomeAssistantError as err:
                errors.append(err)
        if errors:
            raise errors[0]

    for name in (IMPORT_HISTORICAL_DATA_SERVICE_NAME, REBUILD_STATISTICS_SERVICE_NAME):
        hass.services.async_register(DOMAIN, name, _async_handle, schema=_DAYS_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eye On Water from a config entry."""
    account = create_account_from_config(hass, entry.data)
    eye_on_water_data = EyeOnWaterData(hass, account, entry)
    try:
        await eye_on_water_data.client.authenticate()
        _LOGGER.debug("Authentication successful")
    except EyeOnWaterAuthError as error:
        msg = "Username or password was not accepted"
        raise ConfigEntryAuthFailed(msg) from error
    except TimeoutError as error:
        raise ConfigEntryNotReady from error

    try:
        await eye_on_water_data.setup()
    except EyeOnWaterAuthError as error:
        msg = "Authentication failed while fetching meters"
        raise ConfigEntryAuthFailed(msg) from error
    except EyeOnWaterException as error:
        raise ConfigEntryNotReady from error

    if not eye_on_water_data.meters:
        # Discovery returning nothing is not a valid steady state: every
        # account has at least one meter.  Failing here keeps the entry in a
        # visible error state instead of loading "successfully" with no
        # entities and no explanation (#180).
        msg = (
            "No meters found for this account. This usually means the "
            "EyeOnWater session is not authenticated."
        )
        raise ConfigEntryNotReady(msg)

    async def async_update_data() -> EyeOnWaterData:
        _LOGGER.debug("Fetching latest data")
        await eye_on_water_data.read_meters()
        return eye_on_water_data

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name="EyeOnWater",
        update_method=async_update_data,
        update_interval=SCAN_INTERVAL,
        request_refresh_debouncer=debounce.Debouncer(
            hass,
            _LOGGER,
            cooldown=DEBOUNCE_COOLDOWN,
            immediate=True,
        ),
    )

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        DATA_COORDINATOR: coordinator,
        DATA_SMART_METER: eye_on_water_data,
    }

    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget what was imported for a removed config entry."""
    await async_remove_history(hass, entry.entry_id)
