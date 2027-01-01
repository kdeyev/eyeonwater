"""Support for EyeOnWater binary sensors."""

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from pyonwater import Meter

from .const import DATA_COORDINATOR, DATA_SMART_METER, DOMAIN, WATER_METER_NAME
from .statistic_helper import normalize_id


@dataclass
class Description:
    """Binary sensor description."""

    key: str
    device_class: BinarySensorDeviceClass
    translation_key: str | None = None
    enabled_by_default: bool = True


FLAG_SENSORS = [
    Description(
        key="leak",
        translation_key="leak",
        device_class=BinarySensorDeviceClass.MOISTURE,
    ),
    Description(
        key="encoder_leak",
        translation_key="encoderleak",
        device_class=BinarySensorDeviceClass.MOISTURE,
        enabled_by_default=False,
    ),
    Description(
        key="empty_pipe",
        translation_key="emptypipe",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
    Description(
        key="tamper",
        translation_key="tamper",
        device_class=BinarySensorDeviceClass.TAMPER,
    ),
    Description(
        key="cover_removed",
        translation_key="coverremoved",
        device_class=BinarySensorDeviceClass.TAMPER,
    ),
    Description(
        key="reverse_flow",
        translation_key="reverseflow",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
    Description(
        key="low_battery",
        device_class=BinarySensorDeviceClass.BATTERY,
    ),
    Description(
        key="battery_charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
    ),
    Description(
        key="endpoint_reading_missed",
        translation_key="endpointreadingmissed",
        device_class=BinarySensorDeviceClass.PROBLEM,
        enabled_by_default=False,
    ),
    Description(
        key="device_alert",
        translation_key="devicealert",
        device_class=BinarySensorDeviceClass.PROBLEM,
        enabled_by_default=False,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the EyeOnWater sensors."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id][DATA_COORDINATOR]
    meters = hass.data[DOMAIN][config_entry.entry_id][DATA_SMART_METER].meters

    sensors = []
    for meter in meters:
        sensors += [
            (EyeOnWaterBinarySensor(meter, coordinator, description))
            for description in FLAG_SENSORS
        ]

    async_add_entities(sensors, update_before_add=False)


class EyeOnWaterBinarySensor(CoordinatorEntity, RestoreEntity, BinarySensorEntity):
    """Representation of an EyeOnWater binary flag sensor."""

    _attr_has_entity_name = True

    def __init__(
        self,
        meter: Meter,
        coordinator: DataUpdateCoordinator,
        description: Description,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = BinarySensorEntityDescription(
            key=description.key,
            device_class=description.device_class,
            translation_key=description.translation_key,
            entity_registry_enabled_default=description.enabled_by_default,
        )
        self.meter = meter
        self._uuid = normalize_id(meter.meter_uuid)
        self._id = normalize_id(meter.meter_id)
        self._attr_unique_id = f"{description.key}_{self._uuid}"
        self._attr_is_on = False
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._uuid)},
            name=f"{WATER_METER_NAME} {self._id}",
            model=self.meter.meter_info.reading.model,
            manufacturer=self.meter.meter_info.reading.customer_name,
            hw_version=self.meter.meter_info.reading.hardware_version,
            sw_version=self.meter.meter_info.reading.firmware_version,
        )

    def get_flag(self) -> bool:
        """Get flag value."""
        flags = self.meter.meter_info.reading.flags
        if flags is None:
            # Some meters omit "flags" from their register payload entirely.
            return False
        return bool(getattr(flags, self.entity_description.key, False))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Call when the coordinator has an update."""
        if self.coordinator.last_update_success:
            self._attr_is_on = self.get_flag()
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Subscribe to updates and set the initial state."""
        await super().async_added_to_hass()

        if self.coordinator.last_update_success:
            # The first refresh ran before this entity existed, so read the flag
            # now instead of reporting "off" until the next poll.
            self._attr_is_on = self.get_flag()
            return

        if last_state := await self.async_get_last_state():
            self._attr_is_on = last_state.state == "on"
